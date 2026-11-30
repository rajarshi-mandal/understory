from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import understory_sim as us

from .geo import bbox_of_corners, grid_corners_lonlat

log = logging.getLogger(__name__)

SIMULATED_SPECIES: tuple[str, ...] = tuple(us.SpeciesCatalog.default().species)

HabitatSource = Literal["rules", "sdm", "best"]
HabitatSetting = Literal["auto", "rules", "sdm", "best"]
HABITAT_SETTINGS: tuple[str, ...] = ("auto", "rules", "sdm", "best")


@dataclass(frozen=True)
class HabitatGrid:
    property_id: str
    grid: dict
    habitat: dict[str, np.ndarray]
    water: np.ndarray | None
    source: HabitatSource
    species_sources: dict[str, str]
    fingerprint: str
    corners: list[tuple[float, float]] = field(repr=False)
    bounds: tuple[float, float, float, float] = field(repr=False)

    @property
    def origin(self) -> tuple[float, float]:
        return float(self.grid["origin"][0]), float(self.grid["origin"][1])

    @property
    def cell_m(self) -> float:
        return float(self.grid["cell_m"])

    @property
    def shape(self) -> tuple[int, int]:
        return int(self.grid["height"]), int(self.grid["width"])


_DIGESTS: dict[tuple[str, int, int], str] = {}


def _stat(path: Path) -> str:
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    digest = _DIGESTS.get(key)
    if digest is None:
        sha = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                sha.update(chunk)
        digest = _DIGESTS[key] = sha.hexdigest()[:16]
    return f"{path.name}:{st.st_size}:{digest}"


class HabitatStore:
    def __init__(self, lexington_dir: Path, source: HabitatSetting = "auto"):
        if source not in HABITAT_SETTINGS:
            raise ValueError(f"habitat source must be one of {HABITAT_SETTINGS}, not {source!r}")
        self.data_dir = lexington_dir
        self.rules_dir = lexington_dir / "habitat"
        self.sdm_dir = lexington_dir / "habitat_sdm"
        self.model_card = self.sdm_dir / "model_card.json"
        self.source: HabitatSetting = source
        self._lock = threading.Lock()
        self._cache: dict[str, HabitatGrid] = {}

    def property_ids(self) -> list[str]:
        if not self.rules_dir.is_dir():
            return []
        return sorted(p.stem for p in self.rules_dir.glob("*.npz") if p.with_suffix(".json").exists())

    def has(self, property_id: str) -> bool:
        return (self.rules_dir / f"{property_id}.npz").exists() and (self.rules_dir / f"{property_id}.json").exists()

    def sdm_available(self, property_id: str) -> bool:
        return (self.sdm_dir / f"{property_id}.npz").exists() and (self.sdm_dir / f"{property_id}.json").exists()

    def source_for(self, property_id: str) -> HabitatSource | None:
        if not self.has(property_id):
            return None
        if self.source == "rules" or not self.sdm_available(property_id):
            return "rules"
        cached = self._cache.get(property_id)
        if cached is not None and cached.fingerprint == self._fingerprint(property_id):
            return cached.source
        if self.source == "auto":
            return "best" if self.model_card.exists() else "sdm"
        return self.source

    def _fingerprint(self, property_id: str) -> str:
        files = [self.rules_dir / f"{property_id}.npz", self.rules_dir / f"{property_id}.json"]
        if self.source != "rules" and self.sdm_available(property_id):
            files += [self.sdm_dir / f"{property_id}.npz", self.sdm_dir / f"{property_id}.json"]
            if self.model_card.exists():
                files.append(self.model_card)
        stamp = "|".join([self.source, *(_stat(f) for f in files)])
        return hashlib.sha256(stamp.encode()).hexdigest()[:16]

    def get(self, property_id: str) -> HabitatGrid | None:
        if not self.has(property_id):
            return None
        fingerprint = self._fingerprint(property_id)
        with self._lock:
            cached = self._cache.get(property_id)
            if cached is not None and cached.fingerprint == fingerprint:
                return cached
        loaded = self._load(property_id, fingerprint)
        with self._lock:
            self._cache[property_id] = loaded
        return loaded

    def _load(self, property_id: str, fingerprint: str) -> HabitatGrid:
        requested = None if self.source == "auto" else self.source
        if requested in ("sdm", "best") and not self.sdm_available(property_id):
            log.warning("%s: no learned habitat bundle; using the hand rules", property_id)
            requested = "rules"
        try:
            data = us.load_property(property_id, str(self.data_dir), source=requested)
        except (OSError, ValueError) as error:
            if requested == "rules":
                raise
            log.warning("%s: cannot use the learned habitat (%s); using the hand rules", property_id, error)
            data = us.load_property(property_id, str(self.data_dir), source="rules")
        grid = dict(data["grid"])
        habitat = {k: np.ascontiguousarray(v, dtype=np.float32) for k, v in data["habitat"].items()}
        missing = [s for s in SIMULATED_SPECIES if s not in habitat]
        if missing:
            log.warning("%s: no habitat band for %s; those species cannot establish there", property_id, missing)
        corners = grid_corners_lonlat(grid["origin"], grid["cell_m"], grid["width"], grid["height"])
        log.info("Loaded %s habitat for %s (%dx%d)", data["source"], property_id, grid["width"], grid["height"])
        return HabitatGrid(
            property_id=property_id,
            grid=grid,
            habitat=habitat,
            water=None if data["water"] is None else np.ascontiguousarray(data["water"], dtype=np.float32),
            source=data["source"],
            species_sources=dict(data.get("species_sources") or {s: data["source"] for s in habitat}),
            fingerprint=fingerprint,
            corners=corners,
            bounds=bbox_of_corners(corners),
        )
