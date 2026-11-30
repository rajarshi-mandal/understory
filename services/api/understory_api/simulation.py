from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import understory_sim as us

from .contracts import Patch, SkippedPatch
from .habitat import SIMULATED_SPECIES, HabitatGrid

log = logging.getLogger(__name__)

MASK64 = (1 << 64) - 1


def splitmix64(x: int) -> int:
    x = (x + 0x9E3779B97F4A7C15) & MASK64
    z = x
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    return z ^ (z >> 31)


def stable_hash(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")


def derive_seed(seed: int, *parts: int | str) -> int:
    x = seed & MASK64
    for part in parts:
        x = splitmix64(x ^ (stable_hash(part) if isinstance(part, str) else part & MASK64))
    return x & ((1 << 63) - 1)


@dataclass(frozen=True)
class SimPatchSet:
    property_id: str
    patches: list[dict[str, Any]]
    skipped: list[SkippedPatch]
    fingerprint: str
    methods: dict[str, str] = field(default_factory=dict)

    @property
    def ids(self) -> list[str]:
        return [p["id"] for p in self.patches]

    @property
    def species(self) -> list[str]:
        return sorted({p["species"] for p in self.patches})

    def cells(self, patch_id: str) -> int:
        return next(len(p["cells"]) for p in self.patches if p["id"] == patch_id)


def build_patch_set(
    grid: HabitatGrid, patches: Iterable[Patch], methods: Mapping[str, str] | None = None
) -> SimPatchSet:
    included: list[dict[str, Any]] = []
    skipped: list[SkippedPatch] = []
    for patch in sorted(patches, key=lambda p: p.id):
        if patch.status == "cleared":
            skipped.append(SkippedPatch(id=patch.id, species=patch.species, reason="cleared"))
            continue
        if patch.species not in SIMULATED_SPECIES:
            skipped.append(SkippedPatch(id=patch.id, species=patch.species, reason="not_simulated_species"))
            continue
        feature = {
            "type": "Feature",
            "geometry": patch.geometry.model_dump(),
            "properties": {"id": patch.id, "species": patch.species, "status": patch.status,
                           "area_m2": patch.area_m2},
        }
        try:
            [sim_patch] = us.patches_from_geojson(
                json.dumps({"type": "FeatureCollection", "features": [feature]}), grid.grid
            )
        except ValueError:
            skipped.append(SkippedPatch(id=patch.id, species=patch.species, reason="outside_grid"))
            continue
        sim_patch["cells"] = np.asarray(sim_patch["cells"], dtype=np.int64)
        included.append(sim_patch)
    removal_methods = {p["id"]: (methods or {}).get(p["id"], "cut") for p in included}
    return SimPatchSet(grid.property_id, included, skipped, _fingerprint(grid.fingerprint, included, removal_methods),
                       removal_methods)


def _fingerprint(grid_fingerprint: str, patches: list[dict[str, Any]], methods: Mapping[str, str]) -> str:
    digest = hashlib.sha256(grid_fingerprint.encode())
    for p in patches:
        digest.update(f"{p['id']}|{p['species']}|{p['adults_per_cell']}|{methods[p['id']]}|".encode())
        digest.update(p["cells"].tobytes())
    return digest.hexdigest()[:20]


SHARED_FOOTPRINT = 0.5


def shared_footprints(patch_set: SimPatchSet, eligible: Iterable[str],
                      min_share: float = SHARED_FOOTPRINT) -> list[list[str]]:
    wanted = set(eligible)
    spots: list[list[dict[str, Any]]] = []

    def shares(a: dict[str, Any], b: dict[str, Any]) -> bool:
        if a["species"] != b["species"] or patch_set.methods[a["id"]] != patch_set.methods[b["id"]]:
            return False
        smaller = min(len(a["cells"]), len(b["cells"]))
        return smaller > 0 and len(np.intersect1d(a["cells"], b["cells"])) >= min_share * smaller

    for patch in sorted((p for p in patch_set.patches if p["id"] in wanted), key=lambda p: p["id"]):
        spot = next((s for s in spots if all(shares(patch, other) for other in s)), None)
        if spot is None:
            spots.append([patch])
        else:
            spot.append(patch)
    return [[p["id"] for p in s] for s in spots if len(s) > 1]


def merge_patches(grid: HabitatGrid, patch_set: SimPatchSet, groups: Iterable[list[str]]) -> SimPatchSet:
    by_lead = {g[0]: g for g in groups}
    if not by_lead:
        return patch_set
    absorbed = {pid for g in by_lead.values() for pid in g[1:]}
    by_id = {p["id"]: p for p in patch_set.patches}
    merged: list[dict[str, Any]] = []
    for p in patch_set.patches:
        if p["id"] in by_lead:
            parts = [by_id[pid] for pid in by_lead[p["id"]]]
            merged.append({**p, "cells": np.unique(np.concatenate([q["cells"] for q in parts])),
                           "adults_per_cell": max(q["adults_per_cell"] for q in parts)})
        elif p["id"] not in absorbed:
            merged.append(p)
    methods = {p["id"]: patch_set.methods[p["id"]] for p in merged}
    return SimPatchSet(patch_set.property_id, merged, patch_set.skipped,
                       _fingerprint(grid.fingerprint, merged, methods), methods)


@dataclass
class EnsembleRun:
    years: list[int]
    p_invaded: np.ndarray
    expected_m2: list[float]
    se_m2: list[float]
    ci90_m2: list[tuple[float, float]]
    prevented_m2: dict[str, list[float]]
    prevented_se_m2: dict[str, list[float]]
    n_sims: int
    seed: int
    removed: list[str]
    compute_ms: int = 0


class LRUCache:
    def __init__(self, capacity: int):
        self.capacity = capacity
        self._items: OrderedDict[str, Any] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Any:
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
            return None

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)


@dataclass
class Simulator:
    workers: int
    _pool: ThreadPoolExecutor = field(init=False)
    _runs: LRUCache = field(init=False)
    _occupancy: LRUCache = field(init=False)
    _areas: LRUCache = field(init=False)
    _key_locks: tuple[threading.Lock, ...] = field(init=False)

    def __post_init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="sim")
        self._runs = LRUCache(12)
        self._occupancy = LRUCache(64)
        self._areas = LRUCache(1024)
        self._key_locks = tuple(threading.Lock() for _ in range(64))

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _key_lock(self, key: str) -> threading.Lock:
        return self._key_locks[stable_hash(key) % len(self._key_locks)]

    @staticmethod
    def _inputs(grid: HabitatGrid, patch_set: SimPatchSet) -> tuple[dict, dict]:
        habitat = {s: grid.habitat[s] for s in patch_set.species if s in grid.habitat}
        return dict(grid.grid), habitat

    def ensemble(
        self,
        grid: HabitatGrid,
        patch_set: SimPatchSet,
        years: Sequence[int],
        n_sims: int,
        seed: int,
        removed: Sequence[str] = (),
        attribution: bool = True,
        parameter_draws: int = 0,
    ) -> tuple[EnsembleRun, bool]:
        years = sorted(set(years))
        removed = sorted(set(removed))
        key = json.dumps(["ensemble", patch_set.fingerprint, years, n_sims, seed, removed, attribution,
                          parameter_draws])
        cached = self._runs.get(key)
        if cached is not None:
            return cached, True
        with self._key_lock(key):
            cached = self._runs.get(key)
            if cached is not None:
                return cached, True
            run = self._run_ensemble(grid, patch_set, years, n_sims, seed, removed, attribution, parameter_draws)
            self._runs.put(key, run)
            return run, False

    def _run_ensemble(self, grid, patch_set, years, n_sims, seed, removed, attribution, parameter_draws) -> EnsembleRun:
        started = time.perf_counter()
        sim_grid, habitat = self._inputs(grid, patch_set)
        if not patch_set.patches:
            height, width = grid.shape
            zeros = np.zeros((len(years), height, width), np.float32)
            return EnsembleRun(years, zeros, [0.0] * len(years), [0.0] * len(years), [(0.0, 0.0)] * len(years),
                               {}, {}, n_sims, seed, removed)
        out = us.run_local_forecast(
            sim_grid, habitat, patch_set.patches, water=grid.water, horizon_years=max(years), n_sims=n_sims,
            seed=seed, removed_patch_ids=list(removed), removal_methods=patch_set.methods, attribution=attribution,
            parameter_draws=parameter_draws, n_threads=self.workers,
        )
        index = [y - 1 for y in years]
        run = EnsembleRun(
            years=years,
            p_invaded=np.ascontiguousarray(out["p_invaded"][index]),
            expected_m2=[float(out["expected_invaded_m2"][i]) for i in index],
            se_m2=[float(out["se_m2"][i]) for i in index],
            ci90_m2=[(float(out["ci90_m2"][i][0]), float(out["ci90_m2"][i][1])) for i in index],
            prevented_m2={k: [float(v[i]) for i in index] for k, v in out["patch_prevented_m2"].items()},
            prevented_se_m2={k: [float(v[i]) for i in index] for k, v in out["patch_prevented_se_m2"].items()},
            n_sims=n_sims,
            seed=seed,
            removed=list(removed),
        )
        run.compute_ms = round((time.perf_counter() - started) * 1000)
        log.info("Simulated %s: %d sims x %d years, %d patches (%d removed) in %d ms", patch_set.property_id,
                 n_sims, max(years), len(patch_set.patches), len(removed), run.compute_ms)
        return run

    def patch_values(
        self, grid: HabitatGrid, patch_set: SimPatchSet, n_sims: int, seed: int, horizon: int = 5,
        parameter_draws: int = 0,
    ) -> dict[str, tuple[float, float]]:
        run, _ = self.ensemble(grid, patch_set, [horizon], n_sims, seed, removed=(), attribution=True,
                               parameter_draws=parameter_draws)
        return {pid: (run.prevented_m2[pid][0], run.prevented_se_m2[pid][0]) for pid in run.prevented_m2}

    @staticmethod
    def _split(patch_set: SimPatchSet, removed: Iterable[str]) -> dict[str, tuple[str, ...]]:
        chosen = set(removed)
        return {
            species: tuple(sorted(p["id"] for p in patch_set.patches if p["species"] == species and p["id"] in chosen))
            for species in patch_set.species
        }

    def _occupancy_futures(
        self, grid: HabitatGrid, patch_set: SimPatchSet, species: str, removed: tuple[str, ...], n: int, seed: int,
        horizon: int, draws: bool,
    ) -> list[Future[np.ndarray]]:
        key = json.dumps(["occupancy", patch_set.fingerprint, species, removed, n, seed, horizon, draws])
        cached = self._occupancy.get(key)
        if cached is not None:
            return cached
        with self._key_lock(key):
            cached = self._occupancy.get(key)
            if cached is not None:
                return cached
            patches = [p for p in patch_set.patches if p["species"] == species]
            habitat = {species: grid.habitat[species]}
            methods = {pid: patch_set.methods[pid] for pid in removed}
            futures = [
                self._pool.submit(self._one_occupancy, dict(grid.grid), habitat, grid.water, patches, list(removed),
                                  methods, derive_seed(seed, m), horizon, int(draws))
                for m in range(n)
            ]
            self._occupancy.put(key, futures)
            return futures

    @staticmethod
    def _one_occupancy(
        sim_grid, habitat, water, patches, removed, methods, seed, horizon, parameter_draws
    ) -> np.ndarray:
        out = us.run_local_forecast(
            sim_grid, habitat, patches, water=water, horizon_years=horizon, n_sims=1, seed=seed,
            removed_patch_ids=removed, removal_methods=methods, attribution=False, n_threads=1,
            parameter_draws=parameter_draws,
        )
        return np.packbits(out["p_invaded"][horizon - 1].ravel() > 0.5)

    def submit_scenario(
        self, grid: HabitatGrid, patch_set: SimPatchSet, removed: Iterable[str], n: int, seed: int, horizon: int,
        draws: bool = False,
    ) -> None:
        for species, subset in self._split(patch_set, removed).items():
            self._occupancy_futures(grid, patch_set, species, subset, n, seed, horizon, draws)

    def scenario_areas(
        self, grid: HabitatGrid, patch_set: SimPatchSet, removed: Iterable[str], n: int, seed: int, horizon: int,
        draws: bool = False,
    ) -> np.ndarray:
        split = self._split(patch_set, removed)
        key = json.dumps(["areas", patch_set.fingerprint, sorted(split.items()), n, seed, horizon, draws])
        cached = self._areas.get(key)
        if cached is not None:
            return cached.copy()
        parts = [self._occupancy_futures(grid, patch_set, species, subset, n, seed, horizon, draws)
                 for species, subset in split.items()]
        areas = np.zeros(n)
        for m in range(n):
            union = parts[0][m].result().copy()
            for futures in parts[1:]:
                np.bitwise_or(union, futures[m].result(), out=union)
            areas[m] = float(np.bitwise_count(union).sum()) * grid.cell_m**2
        self._areas.put(key, areas)
        return areas.copy()
