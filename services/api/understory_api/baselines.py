from __future__ import annotations

import heapq
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

UNREACHABLE_SECONDS = 1_000_000_000
RANDOM_SEED = 20261026
RANDOM_DRAWS = 31
CM2_PER_M2 = 10_000
BASELINE_NAMES = ("largest_first", "nearest_first", "random")


def java_round(x: float) -> int:
    if math.isnan(x):
        return 0
    if math.isinf(x):
        return (1 << 63) - 1 if x > 0 else -(1 << 63)
    return math.floor(Fraction(x) + Fraction(1, 2))


def seconds(minutes: float) -> int:
    return java_round(minutes * 60)


def round_to(value: float, decimals: int) -> float:
    scale = math.pow(10, decimals)
    return java_round(value * scale) / scale


def minutes(secs: int) -> float:
    return round_to(secs / 60.0, 1)


class JavaRandom:
    _MULTIPLIER = 0x5DEECE66D
    _ADDEND = 0xB
    _MASK = (1 << 48) - 1

    def __init__(self, seed: int):
        self._seed = (seed ^ self._MULTIPLIER) & self._MASK

    def _next(self, bits: int) -> int:
        self._seed = (self._seed * self._MULTIPLIER + self._ADDEND) & self._MASK
        return self._seed >> (48 - bits)

    def next_int(self, bound: int) -> int:
        if bound <= 0:
            raise ValueError("bound must be positive")
        r = self._next(31)
        m = bound - 1
        if bound & m == 0:
            return (bound * r) >> 31
        u = r
        while True:
            r = u % bound
            if u - r + m < (1 << 31):
                return r
            u = self._next(31)


def java_shuffle(items: list[Any], rnd: JavaRandom) -> None:
    for i in range(len(items), 1, -1):
        j = rnd.next_int(i)
        items[i - 1], items[j] = items[j], items[i - 1]


def ceil_div(a: int, b: int) -> int:
    return -(-a // b)


@dataclass(frozen=True)
class MirrorTask:
    patch_id: str
    node: str
    access_seconds: int
    effort_seconds: int
    max_workers: int
    dumpster_seconds: int
    value_m2: float
    required_skill: str | None
    open_second: int | None = None
    close_second: int | None = None

    @property
    def value_cm2(self) -> int:
        return java_round(self.value_m2 * CM2_PER_M2)

    def workers(self, group_size: int) -> int:
        return max(1, min(group_size, self.max_workers))

    def work_seconds(self, group_size: int) -> int:
        return self.access_seconds + ceil_div(self.effort_seconds, self.workers(group_size))

    def start_second(self, arrival: int) -> int:
        return arrival if self.open_second is None else max(arrival, self.open_second)

    def departure_second(self, arrival: int, group_size: int) -> int:
        return self.start_second(arrival) + self.work_seconds(group_size)

    def late_seconds(self, departure: int) -> int:
        return 0 if self.close_second is None else max(0, departure - self.close_second)


@dataclass(frozen=True)
class MirrorGroup:
    id: str
    size: int
    skills: frozenset[str]
    start: str
    end: str
    available_seconds: int

    def qualified(self, task: MirrorTask) -> bool:
        return task.required_skill is None or task.required_skill in self.skills


class WalkMatrix:
    def __init__(self, edges: Sequence[tuple[str, str, float]], nodes: Sequence[str], speed_mps: float = 1.2):
        adjacency: dict[str, list[tuple[str, float]]] = {}
        for a, b, length in edges:
            adjacency.setdefault(a, []).append((b, length))
            adjacency.setdefault(b, []).append((a, length))
        self._metres: dict[tuple[str, str], float] = {}
        self._seconds: dict[tuple[str, str], int] = {}
        unique = list(dict.fromkeys(nodes))
        for source in unique:
            distances = self._dijkstra(adjacency, source)
            for target in unique:
                metres = distances.get(target, math.inf)
                self._metres[source, target] = metres
                self._seconds[source, target] = (
                    UNREACHABLE_SECONDS if math.isinf(metres) else java_round(metres / speed_mps)
                )

    @classmethod
    def shortest_metres(cls, edges: Sequence[tuple[str, str, float]], source: str) -> dict[str, float]:
        adjacency: dict[str, list[tuple[str, float]]] = {}
        for a, b, length in edges:
            adjacency.setdefault(a, []).append((b, length))
            adjacency.setdefault(b, []).append((a, length))
        return cls._dijkstra(adjacency, source)

    @staticmethod
    def _dijkstra(adjacency: dict[str, list[tuple[str, float]]], source: str) -> dict[str, float]:
        distances = {source: 0.0}
        queue = [(0.0, source)]
        while queue:
            d, node = heapq.heappop(queue)
            if d > distances[node]:
                continue
            for neighbour, length in adjacency.get(node, ()):
                candidate = d + length
                if candidate < distances.get(neighbour, math.inf):
                    distances[neighbour] = candidate
                    heapq.heappush(queue, (candidate, neighbour))
        return distances

    def seconds(self, a: str, b: str) -> int:
        return self._seconds[a, b]

    def metres(self, a: str, b: str) -> float:
        return self._metres[a, b]


@dataclass
class Schedule:
    group: MirrorGroup
    tasks: list[MirrorTask]
    visits: list[tuple[int, int, int, int]]
    return_second: int
    walk_seconds: int
    walk_metres: float

    @classmethod
    def of(cls, group: MirrorGroup, tasks: Sequence[MirrorTask], walk: WalkMatrix) -> Schedule:
        at, clock, walk_s, walk_m = group.start, 0, 0, 0.0
        visits = []
        for task in tasks:
            leg = walk.seconds(at, task.node)
            walk_s += leg
            walk_m += walk.metres(at, task.node)
            arrival = clock + leg
            clock = task.departure_second(arrival, group.size)
            visits.append((arrival, task.start_second(arrival), clock, task.workers(group.size)))
            at = task.node
        home = walk.seconds(at, group.end)
        return cls(group, list(tasks), visits, clock + home, walk_s + home, walk_m + walk.metres(at, group.end))

    @property
    def feasible(self) -> bool:
        return self.return_second <= self.group.available_seconds and all(
            self.group.qualified(t) and t.late_seconds(dep) == 0
            for t, (_, _, dep, _) in zip(self.tasks, self.visits, strict=True)
        )

    @property
    def value_cm2(self) -> int:
        return sum(t.value_cm2 for t in self.tasks)

    @property
    def dumpster_seconds(self) -> int:
        return sum(t.dumpster_seconds for t in self.tasks)

    @property
    def busy_person_seconds(self) -> int:
        busy = self.group.size * self.walk_seconds
        for task, (_, start, departure, workers) in zip(self.tasks, self.visits, strict=True):
            busy += self.group.size * task.access_seconds + workers * (departure - start - task.access_seconds)
        return busy


@dataclass(frozen=True)
class Site:
    pile: str
    people: int
    last_return_second: int
    loading_person_seconds: int
    budget_seconds: int

    @classmethod
    def of(cls, pile: str, schedules: Sequence[Schedule]) -> Site:
        return cls(pile, sum(s.group.size for s in schedules), max((s.return_second for s in schedules), default=0),
                   sum(s.dumpster_seconds for s in schedules),
                   max((s.group.available_seconds for s in schedules), default=0))

    @property
    def loading_seconds(self) -> int:
        return 0 if self.people == 0 else ceil_div(self.loading_person_seconds, self.people)

    @property
    def end_second(self) -> int:
        return self.last_return_second + self.loading_seconds

    @property
    def person_seconds(self) -> int:
        return self.people * self.end_second


def sites_of(schedules: Sequence[Schedule]) -> list[Site]:
    by_pile: dict[str, list[Schedule]] = {}
    for s in schedules:
        by_pile.setdefault(s.group.end, []).append(s)
    return [Site.of(pile, routes) for pile, routes in by_pile.items()]


def day_feasible(schedules: Sequence[Schedule]) -> bool:
    return all(s.feasible for s in schedules) and all(
        site.end_second <= site.budget_seconds for site in sites_of(schedules))


def plan_totals(schedules: Sequence[Schedule], whole_day: bool = True) -> dict[str, float | int]:
    value = 0.0
    tasks = work = effort = walk_s = wait = 0
    walk_m = 0.0
    for s in schedules:
        value += math.fsum(t.value_m2 for t in s.tasks)
        tasks += len(s.tasks)
        work += sum(departure - start for _, start, departure, _ in s.visits)
        effort += sum(t.effort_seconds for t in s.tasks)
        walk_s += s.walk_seconds
        wait += sum(start - arrival for arrival, start, _, _ in s.visits)
        walk_m += s.walk_metres
    busy = sum(s.busy_person_seconds for s in schedules)
    if whole_day:
        sites = sites_of(schedules)
        loading = max((site.loading_seconds for site in sites), default=0)
        end = max((site.end_second for site in sites), default=0)
        on_site = sum(site.person_seconds for site in sites)
        idle = on_site - busy - sum(site.people * site.loading_seconds for site in sites)
    else:
        (route,) = schedules
        loading, end = 0, route.return_second
        on_site = route.group.size * route.return_second
        idle = on_site - busy
    return {
        "value_m2": round_to(value, 1),
        "tasks_assigned": tasks,
        "work_min": minutes(work),
        "effort_person_min": minutes(effort),
        "walk_min": minutes(walk_s),
        "wait_min": minutes(wait),
        "walk_m": round_to(walk_m, 0),
        "loading_min": minutes(loading),
        "end_min": minutes(end),
        "person_min_on_site": minutes(on_site),
        "idle_person_min": minutes(idle),
        "utilization": round_to(0.0 if on_site == 0 else effort / on_site, 3),
    }


class _Pile:
    def __init__(self) -> None:
        self.routes: list[_PartialRoute] = []
        self.people = 0
        self.budget_seconds = 0
        self.dumpster_seconds = 0

    def add(self, route: _PartialRoute) -> None:
        self.routes.append(route)
        self.people += route.group.size
        self.budget_seconds = max(self.budget_seconds, route.group.available_seconds)

    def ends_in_time(self, route: _PartialRoute, back: int, more_dumpster_seconds: int) -> bool:
        last_return = back
        for other in self.routes:
            if other is not route:
                last_return = max(last_return, other.return_second())
        loading = ceil_div(self.dumpster_seconds + more_dumpster_seconds, self.people)
        return last_return + loading <= self.budget_seconds


@dataclass(eq=False)
class _PartialRoute:
    group: MirrorGroup
    walk: WalkMatrix
    pile: _Pile
    tasks: list[MirrorTask] = field(default_factory=list)
    clock: int = 0
    position: str = ""

    def __post_init__(self) -> None:
        self.position = self.group.start

    def walk_seconds_to(self, task: MirrorTask) -> int:
        return self.walk.seconds(self.position, task.node)

    def return_second(self) -> int:
        return self.clock + self.walk.seconds(self.position, self.group.end)

    def start_if_appended(self, task: MirrorTask) -> int | None:
        if not self.group.qualified(task):
            return None
        arrival = self.clock + self.walk_seconds_to(task)
        departure = task.departure_second(arrival, self.group.size)
        back = departure + self.walk.seconds(task.node, self.group.end)
        late = task.late_seconds(departure) > 0
        over_budget = back > self.group.available_seconds or not self.pile.ends_in_time(
            self, back, task.dumpster_seconds)
        return None if late or over_budget else task.start_second(arrival)

    def append(self, task: MirrorTask) -> None:
        self.clock = task.departure_second(self.clock + self.walk_seconds_to(task), self.group.size)
        self.position = task.node
        self.tasks.append(task)
        self.pile.dumpster_seconds += task.dumpster_seconds


def _routes_for(groups: Sequence[MirrorGroup], walk: WalkMatrix) -> list[_PartialRoute]:
    piles: dict[str, _Pile] = {}
    routes = []
    for group in groups:
        pile = piles.setdefault(group.end, _Pile())
        route = _PartialRoute(group, walk, pile)
        pile.add(route)
        routes.append(route)
    return routes


def _append_in_order(groups, ordered, walk) -> list[Schedule]:
    routes = _routes_for(groups, walk)
    for task in ordered:
        soonest, soonest_start = None, None
        for route in routes:
            start = route.start_if_appended(task)
            if start is not None and (soonest_start is None or start < soonest_start):
                soonest, soonest_start = route, start
        if soonest is not None:
            soonest.append(task)
    return [Schedule.of(r.group, r.tasks, walk) for r in routes]


def largest_first(groups, tasks, walk) -> list[Schedule]:
    order = sorted(tasks, key=lambda t: (-t.value_m2, t.patch_id))
    return _append_in_order(groups, order, walk)


def nearest_first(groups, tasks, walk) -> list[Schedule]:
    routes = _routes_for(groups, walk)
    remaining = list(tasks)
    active = list(routes)
    while active:
        route = min(active, key=lambda r: r.clock)
        feasible = [t for t in remaining if route.start_if_appended(t) is not None]
        if feasible:
            nearest = min(feasible, key=lambda t: (route.walk_seconds_to(t), -t.value_m2, t.patch_id))
            route.append(nearest)
            remaining.remove(nearest)
        else:
            active.remove(route)
    return [Schedule.of(r.group, r.tasks, walk) for r in routes]


def random_order(groups, tasks, walk, seed: int = RANDOM_SEED, draws: int = RANDOM_DRAWS) -> list[Schedule]:
    rnd = JavaRandom(seed)
    plans = []
    for _ in range(draws):
        order = list(tasks)
        java_shuffle(order, rnd)
        plans.append(_append_in_order(groups, order, walk))
    plans.sort(key=lambda plan: sum(s.value_cm2 for s in plan))
    return plans[draws // 2]


def prefilter(groups: Sequence[MirrorGroup], tasks: Sequence[MirrorTask], walk: WalkMatrix):
    candidates, excluded = [], {}
    for task in tasks:
        qualified = [g for g in groups if g.qualified(task)]
        if not qualified:
            excluded[task.patch_id] = "no_qualified_volunteer"
        elif not any(day_feasible([Schedule.of(other, [task] if other is g else [], walk) for other in groups])
                     for g in qualified):
            excluded[task.patch_id] = "out_of_reach"
        else:
            candidates.append(task)
    return candidates, excluded


@dataclass(frozen=True)
class BaselinePlan:
    name: str
    schedules: list[Schedule]

    @property
    def selected_patch_ids(self) -> list[str]:
        return [t.patch_id for s in self.schedules for t in s.tasks]

    @property
    def totals(self) -> dict[str, float | int]:
        return plan_totals(self.schedules)


def replay_baselines(
    groups: Sequence[MirrorGroup], tasks: Sequence[MirrorTask], walk: WalkMatrix
) -> tuple[dict[str, BaselinePlan], dict[str, str]]:
    candidates, excluded = prefilter(groups, tasks, walk)
    plans = {
        "largest_first": BaselinePlan("largest_first", largest_first(groups, candidates, walk)),
        "nearest_first": BaselinePlan("nearest_first", nearest_first(groups, candidates, walk)),
        "random": BaselinePlan("random", random_order(groups, candidates, walk)),
    }
    return plans, excluded


def totals_match(replayed: dict[str, float | int], reported: dict[str, Any]) -> bool:
    tolerances = {"value_m2": 0.051, "walk_m": 1e-9, "utilization": 1e-9}
    for key, value in replayed.items():
        other = reported.get(key)
        if other is None or abs(float(value) - float(other)) > tolerances.get(key, 1e-9):
            return False
    return True
