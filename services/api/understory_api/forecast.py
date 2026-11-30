from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from pathlib import Path

import understory_sim as us

from .contracts import ForecastGrid, ForecastLayer, ForecastPatch, LocalForecastRequest, LocalForecastResponse, Patch
from .errors import APIError
from .habitat import HabitatStore
from .raster import probability_png_b64, risk_rgba_png_b64
from .simulation import LRUCache, Simulator, build_patch_set
from .task_policy import TaskPolicy

log = logging.getLogger(__name__)

CACHE_VERSION = 3
SIM_PARAMS_SHA = hashlib.sha256(us.default_species_params_json().encode()).hexdigest()[:12]


class ForecastError(APIError):
    pass


class ForecastService:
    def __init__(self, simulator: Simulator, habitat: HabitatStore, cache_dir: Path, policy: TaskPolicy | None = None):
        self.simulator = simulator
        self.habitat = habitat
        self.policy = policy
        self.cache_dir = cache_dir / "forecast"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._memory = LRUCache(16)

    def forecast(self, request: LocalForecastRequest, patches: list[Patch], base_year: int) -> LocalForecastResponse:
        grid = self.habitat.get(request.property_id)
        if grid is None:
            raise ForecastError(404, "no_habitat_grid",
                                f"{request.property_id} has no habitat grid; forecasts cover "
                                f"{', '.join(self.habitat.property_ids()) or 'no properties yet'}")
        methods = None if self.policy is None else {p.id: self.policy.removal_method(p) for p in patches}
        patch_set = build_patch_set(grid, patches, methods)
        known = {p.id for p in patches}
        unknown = sorted(set(request.removed_patch_ids) - known)
        if unknown:
            raise ForecastError(422, "unknown_patch", "removed_patch_ids lists patches this property does not have",
                                [f"unknown patch id {pid!r}" for pid in unknown])
        removed = sorted(set(request.removed_patch_ids) & set(patch_set.ids))

        key = hashlib.sha256(json.dumps(
            [CACHE_VERSION, SIM_PARAMS_SHA, request.property_id, patch_set.fingerprint, request.horizon_years,
             request.n_sims, request.seed, removed, request.parameter_draws, base_year]).encode()).hexdigest()[:32]
        cached = self._memory.get(key) or self._read_disk(key)
        if cached is not None:
            self._memory.put(key, cached)
            return cached.model_copy(update={"cached": True})

        started = time.perf_counter()
        run, _ = self.simulator.ensemble(grid, patch_set, request.horizon_years, request.n_sims, request.seed,
                                         removed, attribution=True, parameter_draws=request.parameter_draws)
        layers = [
            ForecastLayer(
                year=year,
                p_invaded_png_b64=probability_png_b64(run.p_invaded[i]),
                p_invaded_rgba_png_b64=risk_rgba_png_b64(run.p_invaded[i]),
                expected_invaded_m2=round(run.expected_m2[i], 1),
                ci90_m2=(round(run.ci90_m2[i][0], 1), round(run.ci90_m2[i][1], 1)),
                se_m2=round(run.se_m2[i], 2),
            )
            for i, year in enumerate(run.years)
        ]
        response = LocalForecastResponse(
            property_id=request.property_id,
            grid=ForecastGrid(origin=grid.origin, cell_m=grid.cell_m, width=grid.shape[1], height=grid.shape[0]),
            bounds=tuple(round(v, 7) for v in grid.bounds),
            corners=grid.corners,
            base_year=base_year,
            layers=layers,
            per_patch_seed_shadow_m2={pid: round(v[-1], 1) for pid, v in sorted(run.prevented_m2.items())},
            per_patch_prevented_m2={pid: [round(x, 1) for x in v] for pid, v in sorted(run.prevented_m2.items())},
            per_patch_prevented_se_m2={pid: [round(x, 2) for x in v] for pid, v in sorted(run.prevented_se_m2.items())},
            per_patch_removal_method={pid: patch_set.methods[pid] for pid in sorted(run.prevented_m2)},
            patches=[ForecastPatch(id=p["id"], species=p["species"], cells=len(p["cells"]), removed=p["id"] in removed,
                                   removal_method=patch_set.methods[p["id"]])
                     for p in patch_set.patches],
            skipped_patches=patch_set.skipped,
            removed_patch_ids=removed,
            n_sims=request.n_sims,
            seed=request.seed,
            parameter_draws=request.parameter_draws,
            habitat_source=grid.source,
            species_sources=grid.species_sources,
            cached=False,
            compute_ms=round((time.perf_counter() - started) * 1000),
        )
        self._memory.put(key, response)
        self._write_disk(key, response)
        return response

    def _path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def _read_disk(self, key: str) -> LocalForecastResponse | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            return LocalForecastResponse.model_validate_json(path.read_bytes())
        except ValueError:
            log.warning("Discarding unreadable forecast cache entry %s", path.name)
            path.unlink(missing_ok=True)
            return None

    def _write_disk(self, key: str, response: LocalForecastResponse) -> None:
        handle, temp = tempfile.mkstemp(dir=self.cache_dir, prefix=".", suffix=".json")
        try:
            with os.fdopen(handle, "wb") as f:
                f.write(response.model_dump_json().encode())
            os.replace(temp, self._path(key))
        except OSError as error:
            Path(temp).unlink(missing_ok=True)
            log.warning("Could not write forecast cache: %s", error)
