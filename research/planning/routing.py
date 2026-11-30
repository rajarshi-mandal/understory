from __future__ import annotations

import json
import math
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from common import LEX, java_round

WALK_SPEED_MPS = 1.2
UNREACHABLE_S = 1_000_000_000


class TrailNetwork:
    def __init__(self, pid: str, trailhead: str | None = None, graph: dict | None = None,
                 max_segment_m: float | None = 20.0):
        g = graph or json.loads((LEX / "trail_graph.json").read_text())
        info = g["properties"][pid]
        comps = set(info["components"])
        nodes = {n["id"]: n for n in g["nodes"] if n["component"] in comps}
        if trailhead is None:
            sizes = {c: sum(1 for n in nodes.values() if n["component"] == c) for c in comps}
            heads = [t for t in info["trailhead_node_ids"] if t in nodes]
            trailhead = max(heads, key=lambda t: (sizes[nodes[t]["component"]], -heads.index(t)))
        comp = nodes[trailhead]["component"]
        self.pid = pid
        self.trailhead = trailhead
        self.nodes = {k: dict(v) for k, v in nodes.items() if v["component"] == comp}
        self.edges = [e for e in g["edges"] if e["from"] in self.nodes and e["to"] in self.nodes]
        self.original_node_ids = set(self.nodes)
        if max_segment_m:
            self._densify(max_segment_m)
        self._build()

    def _densify(self, max_segment_m: float) -> None:
        from pyproj import Transformer

        to_xy = Transformer.from_crs("EPSG:4326", "EPSG:26986", always_xy=True)
        to_ll = Transformer.from_crs("EPSG:26986", "EPSG:4326", always_xy=True)
        new_edges = []
        for e in self.edges:
            coords = (e.get("geometry") or {}).get("coordinates")
            if not coords or e["length_m"] <= max_segment_m:
                new_edges.append(e)
                continue
            ll = np.asarray(coords, dtype=float)[:, :2]
            xy = np.column_stack(to_xy.transform(ll[:, 0], ll[:, 1]))
            a = self.nodes[e["from"]]
            if np.hypot(*(xy[0] - [a["x"], a["y"]])) > np.hypot(*(xy[-1] - [a["x"], a["y"]])):
                xy = xy[::-1]
            seg = np.hypot(*np.diff(xy, axis=0).T)
            cum = np.concatenate([[0.0], np.cumsum(seg)])
            k = int(np.ceil(cum[-1] / max_segment_m))
            if k <= 1 or cum[-1] <= 0:
                new_edges.append(e)
                continue
            cuts = np.linspace(0.0, cum[-1], k + 1)
            pts = np.column_stack([np.interp(cuts, cum, xy[:, 0]), np.interp(cuts, cum, xy[:, 1])])
            ids = [e["from"]] + [f"{e['id']}#{j}" for j in range(1, k)] + [e["to"]]
            for j in range(1, k):
                lon, lat = to_ll.transform(*pts[j])
                self.nodes[ids[j]] = {"id": ids[j], "lon": round(lon, 7), "lat": round(lat, 7), "x": float(pts[j][0]),
                                      "y": float(pts[j][1]), "component": self.nodes[e["from"]]["component"]}
            scale = e["length_m"] / cum[-1]
            for j in range(k):
                inside = (cum > cuts[j]) & (cum < cuts[j + 1])
                piece = np.vstack([pts[j], xy[inside], pts[j + 1]])
                lonlat = np.column_stack(to_ll.transform(piece[:, 0], piece[:, 1]))
                new_edges.append({"id": f"{e['id']}/{j}", "from": ids[j], "to": ids[j + 1],
                                  "length_m": round(float(np.hypot(*np.diff(piece, axis=0).T).sum() * scale), 2),
                                  "geometry": {"type": "LineString", "coordinates": np.round(lonlat, 7).tolist()}})
        self.edges = new_edges

    def _build(self) -> None:
        self.ids = sorted(self.nodes)
        self.index = {k: i for i, k in enumerate(self.ids)}
        n = len(self.ids)
        best: dict[tuple[int, int], float] = {}
        for e in self.edges:
            i, j = self.index[e["from"]], self.index[e["to"]]
            if i == j:
                continue
            key = (min(i, j), max(i, j))
            best[key] = min(best.get(key, math.inf), float(e["length_m"]))
        rows = [k[0] for k in best] + [k[1] for k in best]
        cols = [k[1] for k in best] + [k[0] for k in best]
        vals = list(best.values()) * 2
        self.dist_m = dijkstra(csr_matrix((vals, (rows, cols)), shape=(n, n)), directed=False)
        self.xy = np.array([[self.nodes[k]["x"], self.nodes[k]["y"]] for k in self.ids])
        self.total_length_m = float(sum(e["length_m"] for e in self.edges))

    def walk_seconds(self, u: str, v: str) -> int:
        d = self.dist_m[self.index[u], self.index[v]]
        return UNREACHABLE_S if not np.isfinite(d) else java_round(d / WALK_SPEED_MPS)

    def walk_meters(self, u: str, v: str) -> float:
        return float(self.dist_m[self.index[u], self.index[v]])

    def nearest_node(self, x: float, y: float) -> tuple[str, float]:
        d = np.hypot(self.xy[:, 0] - x, self.xy[:, 1] - y)
        k = int(np.argmin(d))
        return self.ids[k], float(d[k])

    def planner_graph(self) -> dict:
        return {
            "trailhead": self.trailhead,
            "nodes": [{"id": k, "lon": self.nodes[k]["lon"], "lat": self.nodes[k]["lat"]} for k in self.ids],
            "edges": [{"from": e["from"], "to": e["to"], "length_m": e["length_m"], "geometry": e.get("geometry")}
                      for e in self.edges],
        }


def ceil_div(a: int, b: int) -> int:
    return -(-a // b)


@dataclass(frozen=True)
class PTask:
    patch_id: str
    species: str
    node: str
    access_s: int
    effort_s: int
    max_workers: int
    dumpster_s: int
    value: float
    required_skill: str | None = None

    def workers(self, size: int) -> int:
        return max(1, min(size, self.max_workers))

    def work_s(self, size: int) -> int:
        return self.access_s + ceil_div(self.effort_s, self.workers(size))


@dataclass(frozen=True)
class PGroup:
    id: str
    start: str
    end: str
    available_s: int
    skills: frozenset = frozenset({"hand_pull", "cut", "herbicide_licensed"})
    size: int = 1
    members: tuple = ()

    def qualified(self, t: "PTask") -> bool:
        return t.required_skill is None or t.required_skill in self.skills


def make_tasks(tasks: list[dict], values: dict[str, float]) -> list[PTask]:
    out = []
    for t in tasks:
        if "effort_person_min" in t:
            access, effort = java_round(t["access_min"] * 60), java_round(t["effort_person_min"] * 60)
            workers, dumpster = int(t["max_workers"]), java_round(t.get("dumpster_person_min", 0.0) * 60)
        else:
            access, effort, workers, dumpster = 0, java_round(t["work_min"] * 60), 1, 0
        out.append(PTask(t["patch_id"], t["species"], t["node_id"], access, effort, workers, dumpster,
                         float(values[t["patch_id"]]), t.get("required_skill")))
    return out


BASE_SKILLS = frozenset({"hand_pull", "cut"})
LICENSED_SKILLS = frozenset({"hand_pull", "cut", "herbicide_licensed"})


def volunteer_skills(crew: dict, k: int) -> frozenset:
    if "licensed" not in crew:
        return LICENSED_SKILLS
    return LICENSED_SKILLS if k < crew["licensed"] else BASE_SKILLS


def group_of(crew: dict, trailhead: str, gid: str, members: list[int]) -> PGroup:
    skills = frozenset().union(*(volunteer_skills(crew, k) for k in members))
    return PGroup(gid, trailhead, trailhead, java_round(crew["minutes"] * 60), skills, len(members),
                  tuple(f"v{k + 1}" for k in members))


def groups_from_response(response: dict, crew: dict, trailhead: str) -> list[PGroup]:
    return [group_of(crew, trailhead, r["group_id"], [int(m["volunteer_id"][1:]) - 1 for m in r["members"]])
            for r in response["routes"]]


class _Pile:
    def __init__(self):
        self.routes: list[PartialRoute] = []
        self.people = 0
        self.budget_s = 0
        self.dumpster_s = 0

    def add(self, route: PartialRoute) -> None:
        self.routes.append(route)
        self.people += route.group.size
        self.budget_s = max(self.budget_s, route.group.available_s)

    def ends_in_time(self, route: PartialRoute, back: int, more_dumpster_s: int) -> bool:
        last = back
        for other in self.routes:
            if other is not route:
                last = max(last, other.return_s())
        return last + ceil_div(self.dumpster_s + more_dumpster_s, self.people) <= self.budget_s


class PartialRoute:
    def __init__(self, group: PGroup, net: TrailNetwork, pile: _Pile):
        self.group, self.net, self.pile = group, net, pile
        self.position = group.start
        self.clock = 0
        self.tasks: list[PTask] = []

    def walk_to(self, t: PTask) -> int:
        return self.net.walk_seconds(self.position, t.node)

    def return_s(self) -> int:
        return self.clock + self.net.walk_seconds(self.position, self.group.end)

    def start_if_appended(self, t: PTask) -> int | None:
        if not self.group.qualified(t):
            return None
        arrival = self.clock + self.walk_to(t)
        back = arrival + t.work_s(self.group.size) + self.net.walk_seconds(t.node, self.group.end)
        if back > self.group.available_s or not self.pile.ends_in_time(self, back, t.dumpster_s):
            return None
        return arrival

    def append(self, t: PTask) -> None:
        self.clock = self.clock + self.walk_to(t) + t.work_s(self.group.size)
        self.position = t.node
        self.tasks.append(t)
        self.pile.dumpster_s += t.dumpster_s


def _routes(groups: list[PGroup], net: TrailNetwork) -> list[PartialRoute]:
    piles: dict[str, _Pile] = {}
    routes = []
    for g in groups:
        pile = piles.setdefault(g.end, _Pile())
        route = PartialRoute(g, net, pile)
        pile.add(route)
        routes.append(route)
    return routes


def prefilter(groups: list[PGroup], tasks: list[PTask], net: TrailNetwork) -> list[PTask]:
    def alone(g: PGroup, t: PTask) -> bool:
        back = net.walk_seconds(g.start, t.node) + t.work_s(g.size) + net.walk_seconds(t.node, g.end)
        site = [o for o in groups if o.end == g.end]
        last = max([back] + [net.walk_seconds(o.start, o.end) for o in site if o is not g])
        people = sum(o.size for o in site)
        return back <= g.available_s and last + ceil_div(t.dumpster_s, people) <= max(o.available_s for o in site)
    return [t for t in tasks if any(g.qualified(t) and alone(g, t) for g in groups)]


def append_in_order(groups: list[PGroup], ordered: list[PTask], net: TrailNetwork) -> list[list[PTask]]:
    routes = _routes(groups, net)
    for t in ordered:
        soonest, soonest_start = None, None
        for r in routes:
            s = r.start_if_appended(t)
            if s is not None and (soonest_start is None or s < soonest_start):
                soonest, soonest_start = r, s
        if soonest is not None:
            soonest.append(t)
    return [r.tasks for r in routes]


def plan_patch_ids(plan: list[list[PTask]]) -> list[str]:
    return [t.patch_id for route in plan for t in route]
