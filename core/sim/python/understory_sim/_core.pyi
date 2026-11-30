import os
from collections.abc import Mapping, Sequence
from typing import Any, Literal, TypedDict

import numpy as np
import numpy.typing as npt

RemovalMethod = Literal["cut", "pull", "treat"]

class Grid(TypedDict):
    origin: tuple[float, float]
    cell_m: float
    width: int
    height: int

class Patch(TypedDict, total=False):
    id: str
    species: str
    cells: npt.ArrayLike
    adults_per_cell: int

class SpeciesCatalog:
    @staticmethod
    def from_json(json_text: str) -> SpeciesCatalog: ...
    @staticmethod
    def default() -> SpeciesCatalog: ...
    @property
    def species(self) -> list[str]: ...
    def capacity_per_cell(self, species: str, cell_m: float = 2.0) -> int: ...
    def mean_dispersal_m(self, species: str) -> dict[str, float]: ...

def default_species_params_json() -> str: ...
def run_local_forecast(
    grid: Mapping[str, Any],
    habitat: Mapping[str, npt.ArrayLike],
    patches: Sequence[Patch],
    *,
    water: npt.ArrayLike | None = None,
    catalog: SpeciesCatalog | None = None,
    horizon_years: int = 5,
    n_sims: int = 200,
    seed: int = 0,
    removed_patch_ids: Sequence[str] = (),
    removal_methods: Mapping[str, RemovalMethod] | None = None,
    attribution: bool = True,
    n_threads: int = 0,
    parameter_draws: int = 0,
) -> dict[str, Any]:
    pass

def run_removal_scenarios(
    grid: Mapping[str, Any],
    habitat: Mapping[str, npt.ArrayLike],
    patches: Sequence[Patch],
    scenarios: Sequence[Sequence[str | tuple[str, RemovalMethod]]],
    *,
    water: npt.ArrayLike | None = None,
    catalog: SpeciesCatalog | None = None,
    horizon_years: int = 5,
    n_sims: int = 200,
    seed: int = 0,
    n_threads: int = 0,
    parameter_draws: int = 0,
    removal_methods: Mapping[str, RemovalMethod] | None = None,
) -> dict[str, Any]:
    pass

def synthetic_scene(
    width: int = 400,
    height: int = 400,
    cell_m: float = 2.0,
    origin: Sequence[float] = (0.0, 0.0),
    species: Sequence[str] | None = None,
    patches_per_species: int = 3,
    seed: int = 0,
) -> dict[str, Any]:
    pass

def load_property(
    property_id: str,
    data_dir: str | os.PathLike[str] = "data/processed/lexington",
    *,
    source: Literal["best", "sdm", "rules"] | None = None,
    catalog: SpeciesCatalog | None = None,
    riparian_scale_m: float = 15.0,
) -> dict[str, Any]:
    pass

def read_habitat_bundle(
    path: str | os.PathLike[str] | None = None,
    *,
    sidecar_json: str | None = None,
    npz: bytes | None = None,
    riparian_scale_m: float = 15.0,
) -> dict[str, Any]:
    pass

def patches_from_geojson(
    geojson: str,
    grid: Mapping[str, Any],
    *,
    catalog: SpeciesCatalog | None = None,
    property_id: str = "",
    default_point_area_m2: float = 25.0,
) -> list[Patch]: ...
def lonlat_to_epsg26986(lon: npt.ArrayLike, lat: npt.ArrayLike) -> tuple[Any, Any]: ...
def epsg26986_to_lonlat(x: npt.ArrayLike, y: npt.ArrayLike) -> tuple[Any, Any]: ...
def disc_cells(grid: Mapping[str, Any], x: float, y: float, area_m2: float) -> npt.NDArray[np.int64]: ...
def dispersal_kernel(
    species: str,
    channel: str = "seed",
    cell_m: float = 2.0,
    radius_cells: int = 50,
    catalog: SpeciesCatalog | None = None,
) -> npt.NDArray[np.float64]: ...

class PressureFeature(TypedDict, total=False):
    matrix: npt.ArrayLike
    aggregate: Literal["sum", "min"]
    transform: Literal["identity", "log1p", "log"]
    center: float
    scale: float
    empty_value: float

def run_regional_forecast(
    baseline: npt.ArrayLike,
    infested: npt.ArrayLike,
    *,
    features: Sequence[PressureFeature] = (),
    coefficients: npt.ArrayLike | None = None,
    year_effects: npt.ArrayLike | None = None,
    link: Literal["logit", "cloglog", "additive"] = "logit",
    horizon_years: int = 5,
    n_sims: int = 4000,
    seed: int = 0,
    n_threads: int = 0,
) -> dict[str, Any]:
    pass
