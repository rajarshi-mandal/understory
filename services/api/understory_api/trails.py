from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points

from .geo import to_lonlat, to_metres

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrailNode:
    id: str
    lon: float
    lat: float
    x: float
    y: float
    component: int


@dataclass(frozen=True)
class TrailEdge:
    source: str
    target: str
    length_m: float
    geometry: dict[str, Any] | None


@dataclass(frozen=True)
class Access:
    node_id: str
    along_trail_m: float
    offtrail_m: float
    seconds_one_way: float
    trail_path: tuple[tuple[float, float], ...] = ()


@dataclass
class SubGraph:
    nodes: dict[str, TrailNode]
    edges: list[TrailEdge]
    property_components: dict[str, set[int]]
    default_trailheads: dict[str, str]
    _lines_m: list[LineString] | None = field(default=None, repr=False)
    _lines_lonlat: list[list[tuple[float, float]]] | None = field(default=None, repr=False)

    def components_of(self, node_ids: list[str]) -> set[int]:
        return {self.nodes[n].component for n in node_ids if n in self.nodes}

    def _edge_lines_m(self) -> list[LineString]:
        if self._lines_m is None:
            lines, lines_lonlat = [], []
            for e in self.edges:
                a, b = self.nodes[e.source], self.nodes[e.target]
                interior: list[tuple[float, float]] = []
                interior_lonlat: list[tuple[float, float]] = []
                if e.geometry is not None and len(e.geometry["coordinates"]) > 2:
                    lonlat = [(c[0], c[1]) for c in e.geometry["coordinates"]]
                    xs, ys = to_metres([c[0] for c in lonlat], [c[1] for c in lonlat])
                    points = list(zip(xs, ys, strict=True))
                    if Point(points[0]).distance(Point(b.x, b.y)) < Point(points[0]).distance(Point(a.x, a.y)):
                        points.reverse()
                        lonlat.reverse()
                    interior, interior_lonlat = points[1:-1], lonlat[1:-1]
                lines.append(LineString([(a.x, a.y), *interior, (b.x, b.y)]))
                lines_lonlat.append([(a.lon, a.lat), *interior_lonlat, (b.lon, b.lat)])
            self._lines_m, self._lines_lonlat = lines, lines_lonlat
        return self._lines_m

    def _trail_path(self, edge: int, along_m: float, from_source: bool) -> tuple[tuple[float, float], ...]:
        line = self._edge_lines_m()[edge]
        metres, lonlat = list(line.coords), list(self._lines_lonlat[edge])
        if not from_source:
            metres.reverse()
            lonlat.reverse()
        path, walked = [lonlat[0]], 0.0
        for k in range(1, len(metres)):
            rest = along_m - walked
            if rest <= 0.01:
                break
            step = Point(metres[k - 1]).distance(Point(metres[k]))
            if step <= rest + 0.01:
                path.append(lonlat[k])
                walked += step
                continue
            (x0, y0), (x1, y1) = metres[k - 1], metres[k]
            lon, lat = to_lonlat(x0 + rest / step * (x1 - x0), y0 + rest / step * (y1 - y0))
            path.append((round(float(lon), 7), round(float(lat), 7)))
            break
        return tuple(path) if len(path) > 1 else ()

    def access(self, geometry_m: BaseGeometry, components: set[int], trail_speed_mps: float,
               offtrail_speed_mps: float) -> Access | None:
        best: Access | None = None
        walk: tuple[int, float, bool] | None = None

        def consider(node_id: str, along: float, off: float, along_edge: tuple[int, float, bool] | None = None) -> None:
            nonlocal best, walk
            option = Access(node_id, along, off, along / trail_speed_mps + off / offtrail_speed_mps)
            if best is None or (option.seconds_one_way, option.node_id) < (best.seconds_one_way, best.node_id):
                best, walk = option, along_edge

        for node in self.nodes.values():
            if node.component in components:
                consider(node.id, 0.0, geometry_m.distance(Point(node.x, node.y)))
        for i, (edge, line) in enumerate(zip(self.edges, self._edge_lines_m(), strict=True)):
            if self.nodes[edge.source].component not in components or line.length == 0:
                continue
            on_line, on_patch = nearest_points(line, geometry_m)
            fraction = line.project(on_line, normalized=True)
            off = on_line.distance(on_patch)
            consider(edge.source, fraction * edge.length_m, off, (i, fraction * line.length, True))
            consider(edge.target, (1.0 - fraction) * edge.length_m, off, (i, (1.0 - fraction) * line.length, False))
        if best is not None and walk is not None and best.along_trail_m > 0:
            best = replace(best, trail_path=self._trail_path(*walk))
        return best

    def planner_graph(self, trailhead: str) -> dict[str, Any]:
        edges = []
        for e in self.edges:
            edge: dict[str, Any] = {"from": e.source, "to": e.target, "length_m": e.length_m}
            if e.geometry is not None:
                edge["geometry"] = {"type": "LineString", "coordinates": [c[:2] for c in e.geometry["coordinates"]]}
            edges.append(edge)
        return {
            "trailhead": trailhead,
            "nodes": [{"id": n.id, "lon": n.lon, "lat": n.lat} for n in self.nodes.values()],
            "edges": edges,
        }


class TrailNetwork:
    def __init__(self, document: dict[str, Any]):
        self.nodes: dict[str, TrailNode] = {
            n["id"]: TrailNode(n["id"], float(n["lon"]), float(n["lat"]), float(n["x"]), float(n["y"]),
                               int(n["component"]))
            for n in document["nodes"]
        }
        self.edges: list[TrailEdge] = [
            TrailEdge(e["from"], e["to"], float(e["length_m"]), e.get("geometry")) for e in document["edges"]
        ]
        self.index: dict[str, dict[str, Any]] = document.get("properties", {})
        self.component_sizes: dict[int, int] = {}
        for node in self.nodes.values():
            self.component_sizes[node.component] = self.component_sizes.get(node.component, 0) + 1

    @classmethod
    def load(cls, path: Path) -> TrailNetwork | None:
        if not path.exists():
            log.warning("No trail graph at %s; POST /plan is unavailable", path)
            return None
        return cls(json.loads(path.read_text()))

    def components(self, property_id: str) -> set[int]:
        return set(self.index.get(property_id, {}).get("components", []))

    def default_trailhead(self, property_id: str) -> str | None:
        components = self.components(property_id)
        if not components:
            return None
        main = max(components, key=lambda c: (self.component_sizes.get(c, 0), -c))
        info = self.index.get(property_id, {})
        for key in ("trailhead_node_ids", "boundary_node_ids"):
            for node_id in info.get(key, []):
                if node_id in self.nodes and self.nodes[node_id].component == main:
                    return node_id
        return min(n.id for n in self.nodes.values() if n.component == main)

    def subgraph(self, property_ids: list[str]) -> SubGraph:
        property_components = {pid: self.components(pid) for pid in property_ids}
        wanted = set().union(*property_components.values()) if property_components else set()
        nodes = {nid: n for nid, n in self.nodes.items() if n.component in wanted}
        edges = [e for e in self.edges if e.source in nodes and e.target in nodes]
        trailheads = {pid: th for pid in property_ids if (th := self.default_trailhead(pid)) is not None}
        return SubGraph(nodes, edges, property_components, trailheads)
