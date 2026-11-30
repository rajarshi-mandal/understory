from __future__ import annotations

import math
from datetime import UTC, datetime
from datetime import date as Date
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
PHOTO_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
SPECIES_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"

Id = Annotated[str, Field(pattern=ID_PATTERN, examples=["patch-3f2a9c1e"])]
SpeciesKey = Annotated[str, Field(pattern=SPECIES_PATTERN, examples=["oriental_bittersweet"])]
Skill = Literal["hand_pull", "cut", "herbicide_licensed"]
SKILLS: tuple[str, ...] = ("hand_pull", "cut", "herbicide_licensed")
RemovalMethod = Literal["cut", "pull", "treat"]
DEFAULT_SEED = 2026


def iso_utc_ms(value: datetime) -> str:
    value = value.astimezone(UTC)
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


Timestamp = Annotated[AwareDatetime, PlainSerializer(iso_utc_ms, return_type=str, when_used="json")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Open(BaseModel):
    model_config = ConfigDict(extra="allow")


Position = Annotated[list[float], Field(min_length=2, max_length=3, examples=[[-71.2342, 42.4729]])]


def _check_position(position: list[float]) -> None:
    lon, lat = position[0], position[1]
    if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError(f"position {position} is not [lon, lat] in WGS84 degrees")


def _check_ring(ring: list[list[float]]) -> None:
    if len(ring) < 4:
        raise ValueError("a polygon ring needs at least 4 positions")
    if ring[0][:2] != ring[-1][:2]:
        raise ValueError("a polygon ring must be closed (first position == last position)")
    for position in ring:
        _check_position(position)


class PointGeometry(Strict):
    type: Literal["Point"]
    coordinates: Position

    @field_validator("coordinates")
    @classmethod
    def _valid(cls, value: list[float]) -> list[float]:
        _check_position(value)
        return value


class PolygonGeometry(Strict):
    type: Literal["Polygon"]
    coordinates: Annotated[list[list[Position]], Field(min_length=1)]

    @field_validator("coordinates")
    @classmethod
    def _valid(cls, value: list[list[list[float]]]) -> list[list[list[float]]]:
        for ring in value:
            _check_ring(ring)
        return value


class MultiPolygonGeometry(Strict):
    type: Literal["MultiPolygon"]
    coordinates: Annotated[list[list[list[Position]]], Field(min_length=1)]

    @field_validator("coordinates")
    @classmethod
    def _valid(cls, value: list[list[list[list[float]]]]) -> list[list[list[list[float]]]]:
        for polygon in value:
            if not polygon:
                raise ValueError("a polygon needs at least one ring")
            for ring in polygon:
                _check_ring(ring)
        return value


PatchGeometry = Annotated[PointGeometry | PolygonGeometry | MultiPolygonGeometry, Field(discriminator="type")]


class LineStringGeometry(Strict):
    type: Literal["LineString"] = "LineString"
    coordinates: Annotated[list[Position], Field(min_length=2)]


class Feature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str | None = None
    geometry: dict[str, Any] | None
    properties: dict[str, Any]


class FeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[Feature]
    metadata: dict[str, Any] | None = None


class Phenology(Open):
    fruiting: bool | None = None
    colored_leaves: bool | None = None


class PatchPhoto(Open):
    id: Annotated[str, Field(pattern=PHOTO_ID_PATTERN)]
    url: str = Field(description="Absolute URL, or `photos/<id>.jpg` relative to this API for uploaded photos")
    taken_at: Timestamp
    heading_deg: float | None = None


class Decision(Open):
    label: SpeciesKey
    pred_set: list[SpeciesKey]
    action: Literal["pull", "dont_pull", "inspect"]
    alpha: Annotated[float, Field(ge=0, le=1)] | None = None
    decided_by: Literal["model", "steward"] | None = None


class Patch(Open):
    id: Id
    property_id: str | None = None
    species: SpeciesKey
    status: Literal["active", "treated", "cleared", "monitoring"]
    geometry: PatchGeometry
    area_m2: Annotated[float, Field(ge=0)] | None = Field(default=None, description="null until measured")
    height_m: Annotated[float, Field(ge=0)] | None = None
    phenology: Phenology = Field(default_factory=Phenology)
    observed_at: Timestamp
    photos: list[PatchPhoto] = Field(default_factory=list)
    decision: Decision | None = None
    source: Literal["field", "inat", "manual"]

    @model_validator(mode="before")
    @classmethod
    def _null_phenology(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("phenology", ...) is None:
            data = {**data, "phenology": {}}
        return data

    def representative_lonlat(self) -> tuple[float, float]:
        if isinstance(self.geometry, PointGeometry):
            return self.geometry.coordinates[0], self.geometry.coordinates[1]
        rings = (
            self.geometry.coordinates
            if isinstance(self.geometry, PolygonGeometry)
            else [ring for polygon in self.geometry.coordinates for ring in polygon]
        )
        lons = [p[0] for ring in rings for p in ring]
        lats = [p[1] for ring in rings for p in ring]
        return (min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2


class Visit(Open):
    id: Id
    patch_id: Id
    at: Timestamp
    action: Literal["survey", "removed", "treated"]
    effort_person_min: Annotated[int, Field(ge=0, le=24 * 60 * 10)]
    photo_ids: list[str] = Field(default_factory=list)
    notes: str = ""


class PhotoReceipt(Strict):
    id: str
    url: str
    width: int
    height: int
    original_width: int
    original_height: int
    bytes: int
    sha256: str
    downscaled: bool


class LocalForecastRequest(Strict):
    property_id: str = Field(examples=["turning-mill-pond"])
    horizon_years: Annotated[list[Annotated[int, Field(ge=1, le=10)]], Field(min_length=1, max_length=10)] = Field(
        default_factory=lambda: [1, 3, 5], description="Years ahead to return maps for (1..10)"
    )
    n_sims: Annotated[int, Field(ge=1, le=1000)] = Field(default=200, description="Monte Carlo ensemble size")
    removed_patch_ids: list[str] = Field(default_factory=list, description="Patches removed at year 0")
    seed: Annotated[int, Field(ge=0, le=2**63 - 1)] = DEFAULT_SEED
    parameter_draws: Annotated[int, Field(ge=0, le=256)] = Field(
        default=0, description="> 0 propagates parameter uncertainty: simulations cycle through that many parameter "
                               "sets drawn from the literature ranges (0: the cited point values)")

    @field_validator("horizon_years")
    @classmethod
    def _sorted_unique(cls, value: list[int]) -> list[int]:
        return sorted(set(value))


class ForecastGrid(Strict):
    crs: Literal["EPSG:26986"] = "EPSG:26986"
    origin: tuple[float, float] = Field(description="Upper-left (north-west) corner [x0, y0], metres")
    origin_corner: Literal["upper_left"] = "upper_left"
    row_order: Literal["north_to_south"] = "north_to_south"
    cell_m: float
    width: int
    height: int


class ForecastLayer(Strict):
    year: int = Field(description="Years ahead of today")
    p_invaded_png_b64: str = Field(
        description="8-bit grayscale PNG, one pixel per grid cell (row 0 = north): value = round(255 * P(invaded))"
    )
    p_invaded_rgba_png_b64: str = Field(
        description="The same map colorized on the risk ramp with transparency, ready to drape on a map at `corners`"
    )
    expected_invaded_m2: float
    ci90_m2: tuple[float, float] = Field(description="5th and 95th percentile of invaded area across simulations")
    se_m2: float = Field(description="Monte Carlo standard error of expected_invaded_m2")


class ForecastPatch(Strict):
    id: str
    species: str
    cells: int
    removed: bool
    removal_method: RemovalMethod = Field(description="How removing this patch clears it, from its task's skill")


class SkippedPatch(Strict):
    id: str
    species: str
    reason: Literal["not_simulated_species", "outside_grid", "cleared"]


class LocalForecastResponse(Strict):
    property_id: str
    grid: ForecastGrid
    bounds: tuple[float, float, float, float] = Field(description="WGS84 bounding box [west, south, east, north]")
    corners: list[tuple[float, float]] = Field(
        description="Grid corners [lon, lat]: top-left, top-right, bottom-right, bottom-left (MapLibre image order)"
    )
    base_year: int
    layers: list[ForecastLayer]
    per_patch_seed_shadow_m2: dict[str, float] = Field(
        description="Invaded area (m²) that removing each patch alone prevents by the last requested year"
    )
    per_patch_prevented_m2: dict[str, list[float]] = Field(description="The same, for every layer year")
    per_patch_prevented_se_m2: dict[str, list[float]]
    per_patch_removal_method: dict[str, RemovalMethod] = Field(
        default_factory=dict, description="The removal method behind each per-patch value (herbicide skill: treat)")
    patches: list[ForecastPatch]
    skipped_patches: list[SkippedPatch]
    removed_patch_ids: list[str]
    n_sims: int
    seed: int
    parameter_draws: int
    habitat_source: Literal["sdm", "rules", "best"]
    species_sources: dict[str, Literal["sdm", "rules"]] = Field(
        default_factory=dict,
        description="Habitat model each species used ('best' picks per species by held-out validation)")
    cached: bool
    compute_ms: int


class PlanVolunteer(BaseModel):
    id: Id
    name: str | None = None
    skills: list[Skill]
    start_node: str | None = None
    end_node: str | None = None
    minutes_available: Annotated[float, Field(gt=0, le=24 * 60)] | None = None


class PlanGroupInput(BaseModel):
    id: Id | None = None
    name: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    volunteer_ids: Annotated[list[Id], Field(min_length=1, max_length=50)]


class PlanGrouping(BaseModel):
    min_size: Annotated[int, Field(ge=1, le=50)] = 2
    max_size: Annotated[int, Field(ge=1, le=50)] = 5
    groups: Annotated[list[PlanGroupInput], Field(min_length=1, max_length=50)] | None = None

    @model_validator(mode="after")
    def _sizes(self) -> PlanGrouping:
        if self.min_size > self.max_size:
            raise ValueError("min_size must not exceed max_size")
        return self


class PlanRequest(BaseModel):
    property_ids: Annotated[list[str], Field(min_length=1, max_length=10)]
    date: Date | None = None
    volunteers: Annotated[list[PlanVolunteer], Field(min_length=1, max_length=50)]
    minutes_available: Annotated[float, Field(gt=0, le=24 * 60)]
    objective: Literal["prevented_spread"] = "prevented_spread"
    solve_seconds: Annotated[float, Field(gt=0, le=120)] | None = Field(
        default=None, description="Planner time limit; default scales with the number of candidate tasks (1–5 s)"
    )
    trailhead: str | None = Field(default=None, description="Trail node id to start from (default: first trailhead)")
    seed: Annotated[int, Field(ge=0, le=2**63 - 1)] = DEFAULT_SEED
    value_sims: Annotated[int, Field(ge=8, le=1000)] | None = None
    eval_sims: Annotated[int, Field(ge=8, le=1000)] | None = None
    parameter_draws: Annotated[int, Field(ge=0, le=256)] = Field(
        default=0, description="> 0: every simulation also draws its parameters from the literature ranges")
    include_patch_ids: Annotated[list[str], Field(max_length=500)] = Field(
        default_factory=list, description="Patches flagged `forecast: false` (other invasives, which the simulator "
        "doesn't model) to plan anyway, valued by the task policy; they are left out otherwise")
    grouping: PlanGrouping | None = Field(
        default=None, description="Work groups: by default the planner splits the crew into groups of 2 to 5")

    @field_validator("property_ids")
    @classmethod
    def _unique_properties(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("property ids must be unique")
        return value

    @field_validator("volunteers")
    @classmethod
    def _unique_ids(cls, value: list[PlanVolunteer]) -> list[PlanVolunteer]:
        ids = [v.id for v in value]
        if len(set(ids)) != len(ids):
            raise ValueError("volunteer ids must be unique")
        return value


class PlanTotals(Strict):
    value_m2: float
    tasks_assigned: int
    work_min: float = Field(description="Groups' wall-clock minutes at patches (a group of three working 10 min: 10)")
    effort_person_min: float = Field(description="Person-minutes of removal work, hauling included")
    walk_min: float
    wait_min: float
    walk_m: float
    loading_min: float = Field(
        description="End of the day, all hands: carrying the brush piles to the dumpster and loading it")
    end_min: float = Field(description="When the day is over (for one route: when its group is back)")
    person_min_on_site: float = Field(description="Everyone's time from the start until the end")
    idle_person_min: float = Field(
        description="On-site time spent neither walking, working nor loading: waiting for a window, standing by at a "
        "patch with no room to work, or waiting at the pile for the other groups")
    utilization: float = Field(description="Share of on-site time spent on removal work")


class PlanStop(Strict):
    patch_id: str
    patch_ids: list[str] = Field(description="Every patch removed at this stop: more than one when they share a spot")
    species: str
    node_id: str
    arrive_min: int = Field(description="Whole minutes after the workday starts")
    start_min: int
    work_min: int = Field(description="The group's time at the patch: walking in and out, then the shared work")
    depart_min: int
    value_m2: float
    access_min: float = Field(description="Walk in and back out, for the whole group")
    effort_person_min: float = Field(description="Removal and hauling, shared among `workers` of the group")
    workers: int = Field(description="Members working at once (the patch has room for this many)")


class PlanRouteMember(Strict):
    volunteer_id: str
    name: str


class PlanRoute(Strict):
    group_id: str
    group_name: str
    members: list[PlanRouteMember]
    start_node: str
    end_node: str = Field(description="Where the group ends the day: the trailhead, with the dumpster")
    minutes_available: float = Field(description="The group's time: its shortest-staying member's")
    stops: list[PlanStop]
    return_min: float
    path: LineStringGeometry = Field(description="Walk along the trails; two identical points if the group stays")
    totals: PlanTotals


class PlanSite(Strict):
    node_id: str
    people: int
    last_return_min: float
    loading_min: float
    loading_person_min: float
    end_min: float
    minutes_available: float


class PlanGroupingOption(Strict):
    group_sizes: list[int]
    feasible: bool
    value_m2: float = Field(description="Stand-alone values added up (the planner's objective)")
    end_min: float
    person_min_on_site: float
    chosen: bool


class PlanGroupingResult(Strict):
    source: Literal["auto", "given"]
    min_size: int
    max_size: int
    options: list[PlanGroupingOption] = Field(description="Every split of the crew that was planned")


class PlanDay(Strict):
    end_min: float = Field(description="When the day is over: the last pile loaded")
    people: int
    groups: int
    sites: list[PlanSite]
    grouping: PlanGroupingResult


class UnassignedTask(Strict):
    patch_id: str
    patch_ids: list[str] = Field(description="Every patch of this task (more than one when they share a spot)")
    species: str
    value_m2: float
    reason: Literal["no_qualified_volunteer", "out_of_reach", "not_selected"] = Field(
        description="Nobody on the crew has the skill; no group could do it alone in time; or time went elsewhere")


class Baselines(Strict):
    largest_first: float
    nearest_first: float
    random: float


class BaselineDetail(Strict):
    prevented_m2_5yr: float
    ci90: tuple[float, float]
    prevented_m2_5yr_additive: float
    selected_patch_ids: list[str]
    totals: PlanTotals
    advantage_m2: float = Field(description="Mean of (plan − baseline) prevented area over paired simulations")
    advantage_ci90: tuple[float, float]
    p_plan_better: float = Field(description="Share of paired simulations in which the plan prevents strictly more")
    matches_planner: bool = Field(description="The API's replay of this rule reproduces the planner's totals")


class SolverStats(Strict):
    score: str
    feasible: bool
    candidate_tasks: int
    time_limit_s: float
    solve_ms: int
    warm_start: str | None = Field(default=None, description="Greedy plan the search started from")
    fallback: str | None = Field(default=None, description="Set when a greedy plan beat the search and was returned")


class PropertyEvaluation(Strict):
    habitat_source: Literal["sdm", "rules", "best"] | None
    species_sources: dict[str, Literal["sdm", "rules"]] = Field(default_factory=dict)
    base_invaded_m2_5yr: float | None
    simulated_patch_ids: list[str]


class Evaluation(Strict):
    method: str
    n_sims: int
    seed: int
    parameter_draws: int
    horizon_years: int
    properties: dict[str, PropertyEvaluation]


class PlanMetrics(Strict):
    prevented_m2_5yr: float = Field(description="Joint simulation of the selected set: mean prevented area (m²)")
    ci90: tuple[float, float] = Field(description="5th–95th percentile of prevented area across simulations")
    prevented_m2_5yr_additive: float = Field(description="Sum of stand-alone per-patch values (the planner's score)")
    totals: PlanTotals
    baselines: Baselines
    baseline_details: dict[str, BaselineDetail]
    solver: SolverStats
    evaluation: Evaluation


class CandidateTask(Strict):
    patch_id: str = Field(description="The patch, or the first of patches on one spot, which stands for them")
    patch_ids: list[str] = Field(
        description="Every patch this task removes: patches of one species on one spot (sharing at least half of the "
                    "smaller one's simulator cells) are one job, valued as that spot and with all their work")
    property_id: str
    species: str
    node_id: str
    effort_person_min: float = Field(description="Shared person-minutes: handling_min + drag_person_min")
    max_workers: int = Field(description="How many can work the patch at once")
    dumpster_person_min: float = Field(
        description="End of the day, everyone together: carrying its pile to the dumpster (carry_person_min) and "
                    "loading it")
    value_m2: float
    value_se_m2: float | None
    value_source: Literal["simulator", "policy", "unavailable"]
    removal_method: RemovalMethod | None = Field(
        default=None, description="How the simulator clears the patch for value_m2 and the plan's evaluation")
    required_skill: Skill | None
    area_m2: float
    area_source: Literal["measured", "polygon", "default"]
    along_trail_m: float = Field(description="Walk along a trail segment from node_id to where the crew steps off")
    offtrail_m: float = Field(description="Straight-line distance from the trail to the patch")
    access_min: float = Field(description="Walk in and back out, for the whole group")
    handling_min: float = Field(description="Removal work at the patch, in person-minutes (part of effort)")
    drag_person_min: float = Field(
        description="Dragging the cut brush through the brush to a pile beside the patch (part of effort); 0 if none")
    drag_m: float | None = Field(description="Patch to its pile, one way (null when nothing leaves the site)")
    haul_loads: int = Field(description="Loads of cut brush; 0 when nothing leaves the site")
    carry_person_min: float = Field(
        description="End of the day: carrying the pile along the trails to the dumpster (part of dumpster_person_min)")
    carry_m: float | None = Field(description="Pile to the dumpster along the trails, one way")
    pile_node: str | None = Field(description="Trail node beside the patch where its brush is piled")
    dumpster_node: str | None = Field(description="Trail node of the dumpster for this patch's property: its trailhead")


class PlanResponse(Strict):
    selected_patch_ids: list[str] = Field(description="Every patch the plan removes")
    routes: list[PlanRoute] = Field(description="One route per work group")
    day: PlanDay
    unassigned: list[UnassignedTask]
    metrics: PlanMetrics
    tasks: list[CandidateTask]
    trailhead: str
    volunteer_property_ids: dict[str, str | None] = Field(description="Where each volunteer works today")
    date: Date | None
    warnings: list[str]


class ErrorBody(Strict):
    error: str
    message: str
    problems: list[str] = Field(default_factory=list)


def utc_today() -> Date:
    return datetime.now(UTC).date()
