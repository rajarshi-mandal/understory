from __future__ import annotations

import asyncio
import itertools
import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .baselines import (
    BASELINE_NAMES,
    BaselinePlan,
    MirrorGroup,
    MirrorTask,
    WalkMatrix,
    largest_first,
    nearest_first,
    prefilter,
    replay_baselines,
    seconds,
    totals_match,
)
from .contracts import (
    BaselineDetail,
    Baselines,
    CandidateTask,
    Evaluation,
    LineStringGeometry,
    MultiPolygonGeometry,
    Patch,
    PlanDay,
    PlanGrouping,
    PlanMetrics,
    PlanRequest,
    PlanResponse,
    PlanRoute,
    PlanRouteMember,
    PlanStop,
    PlanTotals,
    PolygonGeometry,
    PropertyEvaluation,
    SolverStats,
    UnassignedTask,
)
from .errors import APIError
from .geo import geometry_in_metres
from .habitat import SIMULATED_SPECIES, HabitatGrid, HabitatStore
from .planner_client import PlannerClient
from .simulation import SimPatchSet, Simulator, build_patch_set, derive_seed, merge_patches, shared_footprints
from .task_policy import TaskPolicy
from .trails import SubGraph, TrailNetwork

log = logging.getLogger(__name__)

HORIZON_YEARS = 5
WALKING_SPEED_MPS = 1.2
MAX_CREW_SPLITS = 1024


class PlanInputError(APIError):
    def __init__(self, message: str, problems: list[str] | None = None, status: int = 422):
        super().__init__(status, "invalid_plan_request" if status == 422 else "unavailable", message, problems)


@dataclass
class PropertyData:
    grid: HabitatGrid | None
    patch_set: SimPatchSet | None
    eval_seed: int
    spots: list[list[str]] = field(default_factory=list)

    def members(self, patch_id: str) -> list[str]:
        return next((s for s in self.spots if s[0] == patch_id), [patch_id])


@dataclass
class PlanContext:
    request: PlanRequest
    trailhead: str
    subgraph: SubGraph
    tasks: list[CandidateTask]
    planner_request: dict[str, Any]
    solve_seconds: float
    starts: dict[str, str]
    properties: dict[str, PropertyData]
    policy_values: dict[str, float]
    eval_sims: int
    parameter_draws: int
    crew: dict[str, str | None]
    warnings: list[str] = field(default_factory=list)
    trail_paths: dict[str, tuple[tuple[float, float], ...]] = field(default_factory=dict)


@dataclass
class Replay:
    baselines: dict[str, BaselinePlan]
    excluded: dict[str, str]


def _whole_minutes(value: float) -> int:
    return math.floor(value + 0.5)


def with_trail_walks(coordinates: list[list[float]], stops: list[dict[str, Any]],
                     node_lonlat: Mapping[str, list[float]],
                     trail_paths: Mapping[str, Sequence[tuple[float, float]]]) -> list[list[float]]:
    walks: dict[int, list[list[float]]] = {}
    cursor = 0
    for stop in stops:
        node, walk = node_lonlat.get(stop["node_id"]), trail_paths.get(stop["patch_id"])
        if node is None:
            continue
        at = next((k for k in range(cursor, len(coordinates))
                   if abs(coordinates[k][0] - node[0]) < 1e-7 and abs(coordinates[k][1] - node[1]) < 1e-7), None)
        if at is None:
            continue
        cursor = at
        if walk:
            there = [[lon, lat] for lon, lat in walk]
            walks.setdefault(at, []).extend([*there[1:], *there[-2::-1]])
    if not walks:
        return coordinates
    out: list[list[float]] = []
    for k, point in enumerate(coordinates):
        out.append(point)
        out.extend(walks.get(k, []))
    return out


def trail_metres(subgraph: SubGraph, source: str) -> dict[str, float]:
    return WalkMatrix.shortest_metres([(e.source, e.target, e.length_m) for e in subgraph.edges], source)


def forecast_flag(patch: Patch) -> bool:
    return (patch.model_extra or {}).get("forecast") is not False


def _known_fields(model: type, data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k in model.model_fields}


def _interval(values: np.ndarray) -> tuple[float, float]:
    lo, hi = np.percentile(values, [5, 95])
    return round(float(lo), 1), round(float(hi), 1)


class PlanningService:
    def __init__(
        self,
        simulator: Simulator,
        habitat: HabitatStore,
        trails: TrailNetwork | None,
        policy: TaskPolicy,
        planner: PlannerClient,
        value_sims: int,
        eval_sims: int,
    ):
        self.simulator = simulator
        self.habitat = habitat
        self.trails = trails
        self.policy = policy
        self.planner = planner
        self.value_sims = value_sims
        self.eval_sims = eval_sims

    def property_data(self, property_id: str, patches: Iterable[Patch], seed: int) -> PropertyData:
        grid = self.habitat.get(property_id)
        patches = list(patches)
        methods = {p.id: self.policy.removal_method(p) for p in patches}
        if grid is None:
            return PropertyData(None, None, derive_seed(seed, "evaluate", property_id))
        patch_set = build_patch_set(grid, patches, methods)
        spots = shared_footprints(patch_set, (p.id for p in patches if p.status == "active"))
        return PropertyData(grid, merge_patches(grid, patch_set, spots), derive_seed(seed, "evaluate", property_id),
                            spots)

    def patch_values(self, data: PropertyData, property_id: str, seed: int, n_sims: int, parameter_draws: int = 0):
        if data.grid is None or data.patch_set is None or not data.patch_set.patches:
            return {}
        return self.simulator.patch_values(data.grid, data.patch_set, n_sims, derive_seed(seed, "value", property_id),
                                           HORIZON_YEARS, parameter_draws)

    def warm(self, property_id: str, patches: list[Patch], seed: int) -> None:
        data = self.property_data(property_id, patches, seed)
        if data.grid is None or data.patch_set is None or not data.patch_set.patches:
            return
        self.simulator.submit_scenario(data.grid, data.patch_set, (), self.eval_sims, data.eval_seed, HORIZON_YEARS)
        self.patch_values(data, property_id, seed, self.value_sims)

    def build_context(self, request: PlanRequest, patches: Mapping[str, list[Patch]]) -> PlanContext:
        if self.trails is None:
            raise PlanInputError("The trail graph has not been built (research/geodata).", status=503)
        warnings: list[str] = []
        subgraph = self.trails.subgraph(request.property_ids)
        if not subgraph.nodes:
            raise PlanInputError("None of these properties has mapped trails to plan a route on.",
                                 [f"{pid}: no trail components" for pid in request.property_ids])
        problems = []
        if request.trailhead is not None and request.trailhead not in subgraph.nodes:
            problems.append(f"trailhead {request.trailhead!r} is not a trail node of these properties")
        for i, v in enumerate(request.volunteers):
            for key in ("start_node", "end_node"):
                node = getattr(v, key)
                if node is not None and node not in subgraph.nodes:
                    problems.append(f"volunteers[{i}].{key} {node!r} is not a trail node of these properties")
        if problems:
            raise PlanInputError("Invalid route endpoints", problems)
        trailheads = {pid: subgraph.default_trailheads[pid] for pid in request.property_ids
                      if pid in subgraph.default_trailheads}
        warnings += [f"{pid}: no mapped trails; its patches cannot be planned"
                     for pid in request.property_ids if pid not in trailheads]
        default_trailhead = request.trailhead or next(iter(trailheads.values()))
        explicit = [n for v in request.volunteers for n in (v.start_node, v.end_node) if n]
        walkable = subgraph.components_of([default_trailhead, *trailheads.values(), *explicit])

        value_sims = request.value_sims or self.value_sims
        eval_sims = request.eval_sims or self.eval_sims
        properties = {pid: self.property_data(pid, patches.get(pid, []), request.seed) for pid in request.property_ids}
        draws = request.parameter_draws > 0
        for data in properties.values():
            if data.grid is not None and data.patch_set is not None and data.patch_set.patches:
                self.simulator.submit_scenario(data.grid, data.patch_set, (), eval_sims, data.eval_seed, HORIZON_YEARS,
                                               draws)
        with ThreadPoolExecutor(max_workers=len(properties), thread_name_prefix="values") as pool:
            values = dict(zip(properties, pool.map(
                lambda pid: self.patch_values(properties[pid], pid, request.seed, value_sims, request.parameter_draws),
                properties), strict=True))

        tasks: list[CandidateTask] = []
        policy_values: dict[str, float] = {}
        trail_paths: dict[str, tuple[tuple[float, float], ...]] = {}
        included = set(request.include_patch_ids)
        dumpsters = self._dumpsters(request, subgraph, trailheads)
        dumpster_metres = {node: trail_metres(subgraph, node) for node in set(dumpsters.values())}
        for pid in request.property_ids:
            property_patches = patches.get(pid, [])
            if properties[pid].grid is None and property_patches:
                warnings.append(f"{pid}: no habitat grid, so the simulator cannot value its patches (value 0)")
            components = subgraph.property_components.get(pid, set())
            active = sorted((p for p in property_patches if p.status == "active"), key=lambda p: p.id)
            unforecast = [p.id for p in active if not forecast_flag(p) and p.id not in included]
            if unforecast:
                warnings.append(f"{pid}: {len(unforecast)} other-invasive patch(es) left out, as they have no spread "
                                f"forecast (include_patch_ids plans them): {', '.join(unforecast)}")
            dumpster = dumpsters.get(pid)
            by_id = {p.id: p for p in active}
            absorbed = {m for spot in properties[pid].spots for m in spot[1:]}
            for patch in (p for p in active if p.id not in unforecast and p.id not in absorbed):
                members = [by_id[m] for m in properties[pid].members(patch.id)]
                task = self._candidate(pid, members, subgraph, components & walkable or components, values[pid],
                                       policy_values, trail_paths, warnings, dumpster,
                                       dumpster_metres.get(dumpster, {}))
                if task is not None:
                    tasks.append(task)

        starts = self._assign_crew(request, default_trailhead, trailheads, subgraph, tasks)
        volunteers = []
        for v in request.volunteers:
            volunteer: dict[str, Any] = {"id": v.id, "name": v.name or v.id, "skills": list(dict.fromkeys(v.skills)),
                                         "start_node": starts[v.id]}
            if v.end_node is not None:
                volunteer["end_node"] = v.end_node
            if v.minutes_available is not None:
                volunteer["minutes_available"] = v.minutes_available
            volunteers.append(volunteer)
        solve_seconds = request.solve_seconds or min(5.0, max(1.0, 0.25 * len(tasks)))
        planner_request: dict[str, Any] = {
            "property_ids": request.property_ids,
            "objective": request.objective,
            "minutes_available": request.minutes_available,
            "solve_seconds": solve_seconds,
            "volunteers": volunteers,
            "tasks": [
                {"patch_id": t.patch_id, "species": t.species, "node_id": t.node_id, "access_min": t.access_min,
                 "effort_person_min": t.effort_person_min, "max_workers": t.max_workers,
                 "dumpster_person_min": t.dumpster_person_min, "value_m2": t.value_m2,
                 **({"required_skill": t.required_skill} if t.required_skill else {})}
                for t in tasks
            ],
            "graph": subgraph.planner_graph(default_trailhead),
        }
        if request.grouping is not None:
            planner_request["grouping"] = request.grouping.model_dump(exclude_none=True)
        if request.date is not None:
            planner_request["date"] = request.date.isoformat()

        crew = {v.id: self._property_of(starts[v.id], subgraph, request.property_ids) for v in request.volunteers}
        return PlanContext(request, default_trailhead, subgraph, tasks, planner_request, solve_seconds, starts,
                           properties, policy_values, eval_sims, request.parameter_draws, crew, warnings, trail_paths)

    @staticmethod
    def _dumpsters(request: PlanRequest, subgraph: SubGraph, trailheads: Mapping[str, str]) -> dict[str, str]:
        dumpsters = dict(trailheads)
        if request.trailhead is not None:
            component = subgraph.nodes[request.trailhead].component
            for pid in request.property_ids:
                if component in subgraph.property_components.get(pid, set()):
                    dumpsters[pid] = request.trailhead
        return dumpsters

    def _candidate(self, pid, members: list[Patch], subgraph, components, values, policy_values, trail_paths,
                   warnings, dumpster: str | None, dumpster_metres: Mapping[str, float]) -> CandidateTask | None:
        patch = members[0]
        estimates, accesses = [], []
        for member in members:
            geometry_m = geometry_in_metres(member.geometry.model_dump())
            polygon = isinstance(member.geometry, PolygonGeometry | MultiPolygonGeometry)
            estimates.append(self.policy.estimate(member, geometry_m.area if polygon else None))
            found = subgraph.access(geometry_m, components, WALKING_SPEED_MPS, self.policy.offtrail_speed_mps)
            if found is not None:
                accesses.append(found)
        if not accesses:
            warnings.append(f"{patch.id}: no trail node to work it from; left out")
            return None
        access = min(accesses, key=lambda a: a.seconds_one_way)
        if access.trail_path:
            trail_paths[patch.id] = access.trail_path
        estimate = self.policy.combine(patch.species, estimates)
        access_min = 2.0 * access.seconds_one_way / 60.0
        drag_m: float | None = None
        carry_m: float | None = None
        drag_min = carry_min = 0.0
        if estimate.haul_loads:
            to_dumpster = dumpster_metres.get(access.node_id, math.inf)
            if math.isinf(to_dumpster):
                warnings.append(f"{patch.id}: no trail to the dumpster; its brush is not brought out in the plan")
            else:
                drag_m, carry_m = access.offtrail_m, access.along_trail_m + to_dumpster
                drag_min = self.policy.drag_person_min(estimate, drag_m)
                carry_min = self.policy.carry_person_min(estimate, carry_m)
        removal_method = None
        if patch.id in values:
            value, se = values[patch.id]
            value_source, value_se = "simulator", round(se, 2)
            value = max(0.0, value)
            removal_method = self.policy.removal_method(patch)
        elif patch.species not in SIMULATED_SPECIES:
            value, value_source, value_se = estimate.policy_value_m2, "policy", None
            policy_values[patch.id] = value
        else:
            value, value_source, value_se = 0.0, "unavailable", None
            warnings.append(f"{patch.id}: outside the simulated habitat grid (value 0)")
        hauled = carry_m is not None
        return CandidateTask(
            patch_id=patch.id, patch_ids=[m.id for m in members], property_id=pid, species=patch.species,
            node_id=access.node_id,
            effort_person_min=self.policy.effort_person_min(estimate, drag_min),
            max_workers=estimate.max_workers,
            dumpster_person_min=round(carry_min + estimate.dumpster_person_min if hauled else 0.0, 1),
            value_m2=round(value, 1), value_se_m2=value_se, value_source=value_source,
            removal_method=removal_method, required_skill=estimate.required_skill,
            area_m2=round(estimate.area_m2, 1), area_source=estimate.area_source,
            along_trail_m=round(access.along_trail_m, 1), offtrail_m=round(access.offtrail_m, 1),
            access_min=round(access_min, 1), handling_min=round(estimate.handling_min, 1),
            drag_person_min=round(drag_min, 1), drag_m=round(drag_m, 1) if hauled else None,
            haul_loads=estimate.haul_loads if hauled else 0,
            carry_person_min=round(carry_min, 1), carry_m=round(carry_m, 1) if hauled else None,
            pile_node=access.node_id if hauled else None, dumpster_node=dumpster,
        )

    @staticmethod
    def _mirror_volunteers(request: PlanRequest, starts: Mapping[str, str]) -> list[MirrorGroup]:
        return [
            MirrorGroup(v.id, 1, frozenset(v.skills), starts[v.id], v.end_node or starts[v.id],
                        seconds(v.minutes_available or request.minutes_available))
            for v in request.volunteers if v.id in starts
        ]

    @staticmethod
    def _mirror_groups(request: PlanRequest, routes: list[dict]) -> list[MirrorGroup]:
        people = {v.id: v for v in request.volunteers}
        groups = []
        for route in routes:
            members = [people[m["volunteer_id"]] for m in route["members"]]
            groups.append(MirrorGroup(
                route["group_id"], len(members), frozenset(skill for m in members for skill in m.skills),
                route["start_node"], route["end_node"],
                min(seconds(m.minutes_available or request.minutes_available) for m in members)))
        return groups

    @staticmethod
    def _mirror_tasks(tasks: list[CandidateTask]) -> list[MirrorTask]:
        return [MirrorTask(t.patch_id, t.node_id, seconds(t.access_min), seconds(t.effort_person_min), t.max_workers,
                           seconds(t.dumpster_person_min), t.value_m2, t.required_skill) for t in tasks]

    @staticmethod
    def _walk(subgraph: SubGraph, groups: list[MirrorGroup], tasks: list[MirrorTask],
              extra_nodes: Iterable[str] = ()) -> WalkMatrix:
        nodes = [n for g in groups for n in (g.start, g.end)] + [t.node for t in tasks] + list(extra_nodes)
        return WalkMatrix([(e.source, e.target, e.length_m) for e in subgraph.edges], nodes, WALKING_SPEED_MPS)

    def replay(self, ctx: PlanContext, solved: Mapping[str, Any]) -> Replay:
        groups = self._mirror_groups(ctx.request, list(solved["routes"]))
        tasks = self._mirror_tasks(ctx.tasks)
        baselines, excluded = replay_baselines(groups, tasks, self._walk(ctx.subgraph, groups, tasks))
        return Replay(baselines, excluded)

    def _assign_crew(self, request: PlanRequest, default_trailhead: str, trailheads: Mapping[str, str],
                     subgraph: SubGraph, tasks: list[CandidateTask]) -> dict[str, str]:
        grouping = request.grouping or PlanGrouping()
        given = grouping.groups
        people = {v.id: v for v in request.volunteers}
        units = [list(g.volunteer_ids) for g in given] if given else [[v.id] for v in request.volunteers]
        starts: dict[str, str] = {}
        free: list[list[str]] = []
        for unit in units:
            fixed = next((people[m].start_node for m in unit if people[m].start_node), None)
            if fixed is None:
                free.append(unit)
            else:
                starts.update(dict.fromkeys(unit, fixed))
        sites = [trailheads[pid] for pid in request.property_ids
                 if pid in trailheads and any(t.property_id == pid for t in tasks)]
        if not free:
            return starts
        if request.trailhead is not None or len(sites) <= 1:
            node = request.trailhead or (sites[0] if sites else default_trailhead)
            return {**starts, **{m: node for unit in free for m in unit}}

        mirror_tasks = self._mirror_tasks(tasks)
        walk = self._walk(subgraph, self._mirror_volunteers(request, starts), mirror_tasks, sites)
        crew_size = len(request.volunteers)

        def placed(assignment: Mapping[int, str]) -> dict[str, str]:
            return {**starts, **{m: node for u, node in assignment.items() for m in free[u]}}

        def allowed(assignment: Mapping[int, str]) -> bool:
            if given or crew_size < grouping.min_size:
                return True
            heads: dict[str, int] = {}
            for node in placed(assignment).values():
                heads[node] = heads.get(node, 0) + 1
            return all(n >= grouping.min_size for n in heads.values())

        def score(assignment: Mapping[int, str]) -> tuple[int, int]:
            groups = self._site_groups(request, placed(assignment), grouping)
            candidates, _ = prefilter(groups, mirror_tasks, walk)
            best = (-1, 0)
            for dispatch in (largest_first, nearest_first):
                schedules = dispatch(groups, candidates, walk)
                best = max(best, (sum(s.value_cm2 for s in schedules),
                                  -sum(s.group.size * s.walk_seconds for s in schedules)))
            return best

        if len(sites) ** len(free) <= MAX_CREW_SPLITS:
            splits = [dict(enumerate(combo)) for combo in itertools.product(sites, repeat=len(free))]
            return placed(max([a for a in splits if allowed(a)] or splits, key=score))
        assignment: dict[int, str] = {}
        for u in range(len(free)):
            assignment[u] = max(sites, key=lambda node: score({**assignment, u: node}))
        return placed(assignment)

    @staticmethod
    def _site_groups(request: PlanRequest, starts: Mapping[str, str], grouping: PlanGrouping) -> list[MirrorGroup]:
        people = {v.id: v for v in request.volunteers}

        def group(gid: str, members: list) -> MirrorGroup:
            start = starts[members[0].id]
            return MirrorGroup(gid, len(members), frozenset(s for m in members for s in m.skills), start,
                               members[0].end_node or start,
                               min(seconds(m.minutes_available or request.minutes_available) for m in members))

        if grouping.groups:
            return [group(f"g{i + 1}", [people[m] for m in g.volunteer_ids])
                    for i, g in enumerate(grouping.groups) if all(m in starts for m in g.volunteer_ids)]
        pools: dict[tuple[str, str | None], list] = {}
        for v in request.volunteers:
            if v.id in starts:
                pools.setdefault((starts[v.id], v.end_node), []).append(v)
        groups = []
        for pool in pools.values():
            count = math.ceil(len(pool) / grouping.max_size) if len(pool) >= grouping.min_size else 1
            order = sorted(pool, key=lambda v: "herbicide_licensed" not in v.skills)
            groups += [group(f"g{len(groups) + 1}", sorted(order[b::count], key=pool.index)) for b in range(count)]
        return groups

    @staticmethod
    def _property_of(node_id: str, subgraph: SubGraph, property_ids: list[str]) -> str | None:
        component = subgraph.nodes[node_id].component
        return next((pid for pid in property_ids if component in subgraph.property_components.get(pid, set())), None)

    def submit_evaluations(self, ctx: PlanContext, sets: Iterable[Iterable[str]]) -> None:
        for data in ctx.properties.values():
            if data.grid is None or data.patch_set is None or not data.patch_set.patches:
                continue
            for removed in [(), *sets]:
                self.simulator.submit_scenario(data.grid, data.patch_set, removed, ctx.eval_sims, data.eval_seed,
                                               HORIZON_YEARS, ctx.parameter_draws > 0)

    def evaluate(self, ctx: PlanContext, sets: Mapping[str, list[str]]):
        prevented = {name: np.zeros(ctx.eval_sims) for name in sets}
        per_property: dict[str, PropertyEvaluation] = {}
        for pid, data in ctx.properties.items():
            if data.grid is None or data.patch_set is None or not data.patch_set.patches:
                per_property[pid] = PropertyEvaluation(
                    habitat_source=None if data.grid is None else data.grid.source,
                    species_sources={} if data.grid is None else data.grid.species_sources,
                    base_invaded_m2_5yr=None if data.grid is None else 0.0, simulated_patch_ids=[])
                continue
            ids = set(data.patch_set.ids)
            draws = ctx.parameter_draws > 0
            base = self.simulator.scenario_areas(data.grid, data.patch_set, (), ctx.eval_sims, data.eval_seed,
                                                 HORIZON_YEARS, draws)
            for name, selected in sets.items():
                removed = sorted(set(selected) & ids)
                if removed:
                    after = self.simulator.scenario_areas(data.grid, data.patch_set, removed, ctx.eval_sims,
                                                          data.eval_seed, HORIZON_YEARS, draws)
                    prevented[name] += base - after
            per_property[pid] = PropertyEvaluation(habitat_source=data.grid.source,
                                                   species_sources=data.grid.species_sources,
                                                   base_invaded_m2_5yr=round(float(base.mean()), 1),
                                                   simulated_patch_ids=[m for i in data.patch_set.ids
                                                                        for m in data.members(i)])
        for name, selected in sets.items():
            prevented[name] += sum(ctx.policy_values.get(pid, 0.0) for pid in selected)
        return prevented, per_property

    async def plan(self, request: PlanRequest, patches: Mapping[str, list[Patch]]) -> PlanResponse:
        ctx = await asyncio.to_thread(self.build_context, request, patches)
        solved = await self.planner.solve(ctx.planner_request, ctx.solve_seconds)
        selected = list(solved["selected_patch_ids"])
        self.submit_evaluations(ctx, [selected])
        replay = await asyncio.to_thread(self.replay, ctx, solved)
        baseline_sets = {name: plan.selected_patch_ids for name, plan in replay.baselines.items()}
        self.submit_evaluations(ctx, baseline_sets.values())
        prevented, per_property = await asyncio.to_thread(self.evaluate, ctx, {"plan": selected, **baseline_sets})
        return self._response(ctx, solved, replay, prevented, per_property)

    def _response(self, ctx: PlanContext, solved: dict[str, Any], replayed: Replay, prevented,
                  per_property) -> PlanResponse:
        warnings = list(ctx.warnings)
        reported = solved["metrics"]["baselines"]
        members = {t.patch_id: t.patch_ids for t in ctx.tasks}

        def every_patch(task_ids: Iterable[str]) -> list[str]:
            return [m for i in task_ids for m in members.get(i, [i])]

        details = {}
        for name in BASELINE_NAMES:
            replay = replayed.baselines[name]
            matches = totals_match(replay.totals, reported.get(name, {}))
            if not matches:
                warnings.append(f"The API's replay of the {name} baseline differs from the planner's totals")
                log.warning("Baseline %s replay %s != planner %s", name, replay.totals, reported.get(name))
            advantage = prevented["plan"] - prevented[name]
            details[name] = BaselineDetail(
                prevented_m2_5yr=round(float(prevented[name].mean()), 1),
                ci90=_interval(prevented[name]),
                prevented_m2_5yr_additive=float(replay.totals["value_m2"]),
                selected_patch_ids=every_patch(replay.selected_patch_ids),
                totals=PlanTotals(**_known_fields(PlanTotals, reported.get(name, replay.totals))),
                advantage_m2=round(float(advantage.mean()), 1),
                advantage_ci90=_interval(advantage),
                p_plan_better=round(float((advantage > 0).mean()), 3),
                matches_planner=matches,
            )
        reasons = {u["patch_id"]: u["reason"] for u in solved["unassigned"] if u["reason"] != "not_selected"}
        if reasons != replayed.excluded:
            warnings.append("The planner set aside different tasks than the API's replay of its pre-filter")

        node_lonlat = {n.id: [n.lon, n.lat] for n in ctx.subgraph.nodes.values()}
        routes = []
        for route in solved["routes"]:
            path = route.get("path") or {"type": "LineString", "coordinates": [node_lonlat[route["start_node"]]] * 2}
            path = {**path, "coordinates": with_trail_walks(path["coordinates"], route["stops"], node_lonlat,
                                                            ctx.trail_paths)}
            routes.append(PlanRoute(
                group_id=route["group_id"], group_name=route["group_name"],
                members=[PlanRouteMember(**m) for m in route["members"]],
                start_node=route["start_node"], end_node=route["end_node"],
                minutes_available=route["minutes_available"],
                stops=[PlanStop(
                    patch_id=s["patch_id"], patch_ids=members.get(s["patch_id"], [s["patch_id"]]),
                    species=s["species"], node_id=s["node_id"],
                    arrive_min=_whole_minutes(s["arrive_min"]), start_min=_whole_minutes(s["start_min"]),
                    work_min=_whole_minutes(s["work_min"]), depart_min=_whole_minutes(s["depart_min"]),
                    value_m2=s["value_m2"], access_min=s["access_min"], effort_person_min=s["effort_person_min"],
                    workers=s["workers"]) for s in route["stops"]],
                return_min=route["return_min"], path=LineStringGeometry(**path),
                totals=PlanTotals(**_known_fields(PlanTotals, route["totals"])),
            ))

        plan = prevented["plan"]
        metrics = PlanMetrics(
            prevented_m2_5yr=round(float(plan.mean()), 1),
            ci90=_interval(plan),
            prevented_m2_5yr_additive=float(solved["metrics"]["totals"]["value_m2"]),
            totals=PlanTotals(**_known_fields(PlanTotals, solved["metrics"]["totals"])),
            baselines=Baselines(**{name: details[name].prevented_m2_5yr for name in BASELINE_NAMES}),
            baseline_details=details,
            solver=SolverStats(**_known_fields(SolverStats, solved["metrics"]["solver"])),
            evaluation=Evaluation(
                method="paired single-simulation replicates with common random numbers; 5th-95th percentile interval",
                n_sims=ctx.eval_sims, seed=ctx.request.seed, parameter_draws=ctx.parameter_draws,
                horizon_years=HORIZON_YEARS, properties=per_property),
        )
        return PlanResponse(
            selected_patch_ids=every_patch(solved["selected_patch_ids"]),
            routes=routes,
            day=PlanDay.model_validate(solved["day"]),
            unassigned=[UnassignedTask(**_known_fields(UnassignedTask, u),
                                       patch_ids=members.get(u["patch_id"], [u["patch_id"]]))
                        for u in solved["unassigned"]],
            metrics=metrics,
            tasks=ctx.tasks,
            trailhead=ctx.trailhead,
            volunteer_property_ids=ctx.crew,
            date=ctx.request.date,
            warnings=warnings,
        )
