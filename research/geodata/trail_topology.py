from __future__ import annotations

from collections import defaultdict

import networkx as nx
import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import substring

NODE_TOL_M = 0.05
MIN_SPLIT_GAP_M = 0.25


def _clusters(points: np.ndarray, tol: float) -> np.ndarray:
    parent = np.arange(len(points))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in cKDTree(points).query_pairs(tol, output_type="ndarray"):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return np.array([find(i) for i in range(len(points))])


def _with_ends(line: LineString, start, end) -> LineString:
    coords = list(line.coords)
    coords[0], coords[-1] = tuple(start), tuple(end)
    return LineString(coords)


def snap_endpoints(lines: list[LineString], tol: float) -> list[LineString]:
    ends = np.array([[ln.coords[0][:2], ln.coords[-1][:2]] for ln in lines]).reshape(-1, 2)
    labels = _clusters(ends, tol)
    centroids = {lab: ends[labels == lab].mean(axis=0) for lab in np.unique(labels)}
    snapped = [centroids[lab] for lab in labels]
    return [_with_ends(ln, snapped[2 * i], snapped[2 * i + 1]) for i, ln in enumerate(lines)]


def snap_dangles_to_lines(lines: list[LineString], tol: float) -> tuple[list[LineString], dict]:
    ends = [tuple(np.round(c, 6)) for ln in lines for c in (ln.coords[0][:2], ln.coords[-1][:2])]
    counts = defaultdict(int)
    for e in ends:
        counts[e] += 1
    tree = shapely.STRtree(lines)
    splits: dict[int, list[float]] = defaultdict(list)
    out = list(lines)
    for i, ln in enumerate(lines):
        new_ends = [ln.coords[0][:2], ln.coords[-1][:2]]
        for k, end in enumerate(new_ends):
            if counts[tuple(np.round(end, 6))] > 1:
                continue
            p = Point(end)
            best = None
            for j in tree.query(p, predicate="dwithin", distance=tol):
                if j == i:
                    continue
                d = lines[j].distance(p)
                if best is None or d < best[0]:
                    best = (d, j)
            if best is None:
                continue
            j = best[1]
            s = lines[j].project(p)
            if MIN_SPLIT_GAP_M < s < lines[j].length - MIN_SPLIT_GAP_M:
                q = lines[j].interpolate(s)
                splits[j].append(s)
                new_ends[k] = (q.x, q.y)
        out[i] = _with_ends(ln, *new_ends)
    return out, splits


def _points_of(geom) -> list[Point]:
    if geom.is_empty:
        return []
    if geom.geom_type == "Point":
        return [geom]
    if geom.geom_type in ("LineString", "LinearRing"):
        return [Point(geom.coords[0]), Point(geom.coords[-1])]
    return [p for g in geom.geoms for p in _points_of(g)]


def split_lines(lines: list[LineString], extra_splits: dict[int, list[float]],
                cutters: dict[str, list]) -> tuple[list[tuple[int, LineString]], dict[str, list[Point]]]:
    splits = defaultdict(list, {k: list(v) for k, v in extra_splits.items()})
    tree = shapely.STRtree(lines)
    left, right = tree.query(lines, predicate="intersects")
    for i, j in zip(left, right):
        if i >= j:
            continue
        for pt in _points_of(lines[i].intersection(lines[j])):
            splits[i].append(lines[i].project(pt))
            splits[j].append(lines[j].project(pt))

    crossings: dict[str, list[Point]] = {}
    for label, geoms in cutters.items():
        crossings[label] = []
        if not geoms:
            continue
        ctree = shapely.STRtree(geoms)
        li, ci = ctree.query(lines, predicate="intersects")
        for i, c in zip(li, ci):
            for pt in _points_of(lines[i].intersection(geoms[c])):
                splits[i].append(lines[i].project(pt))
                crossings[label].append(pt)

    pieces = []
    for i, ln in enumerate(lines):
        cuts = sorted(d for d in splits.get(i, []) if MIN_SPLIT_GAP_M < d < ln.length - MIN_SPLIT_GAP_M)
        kept = []
        for d in cuts:
            if not kept or d - kept[-1] >= MIN_SPLIT_GAP_M:
                kept.append(d)
        bounds = [0.0, *kept, ln.length]
        for a, b in zip(bounds, bounds[1:]):
            piece = substring(ln, a, b)
            if piece.geom_type == "LineString" and piece.length > 0:
                pieces.append((i, piece))
    return pieces, crossings


def build_graph(pieces: list[tuple[int, LineString]], attrs: list[dict]) -> nx.MultiGraph:
    ends = np.array([[p.coords[0][:2], p.coords[-1][:2]] for _, p in pieces]).reshape(-1, 2)
    labels = _clusters(ends, NODE_TOL_M)
    node_xy = {lab: ends[labels == lab].mean(axis=0) for lab in np.unique(labels)}
    G = nx.MultiGraph()
    for lab, xy in node_xy.items():
        G.add_node(int(lab), x=float(xy[0]), y=float(xy[1]))
    for k, (src, piece) in enumerate(pieces):
        u, v = int(labels[2 * k]), int(labels[2 * k + 1])
        geom = _with_ends(piece, node_xy[u], node_xy[v])
        if u == v and geom.length < 1.0:
            continue
        a = attrs[src]
        G.add_edge(u, v, geometry=geom, length_m=geom.length, trail_ids=[a["id"]],
                   sources={a["source"]}, names={a["name"]: geom.length} if a.get("name") else {},
                   surfaces={a["surface"]: geom.length} if a.get("surface") else {})
    _split_self_loops(G)
    _drop_duplicate_edges(G)
    return G


def _split_self_loops(G: nx.MultiGraph) -> None:
    loops = [(u, k, d) for u, v, k, d in G.edges(keys=True, data=True) if u == v]
    for u, k, d in loops:
        geom = d["geometry"]
        mid = geom.interpolate(0.5, normalized=True)
        m = max(G.nodes) + 1
        G.add_node(m, x=mid.x, y=mid.y)
        for part in (substring(geom, 0, geom.length / 2), substring(geom, geom.length / 2, geom.length)):
            G.add_edge(u, m, **{**d, "geometry": part, "length_m": part.length})
        G.remove_edge(u, u, k)


def _drop_duplicate_edges(G: nx.MultiGraph, tol_m: float = 2.0) -> None:
    for u, v in {(min(a, b), max(a, b)) for a, b in G.edges()}:
        keys = list(G[u][v])
        kept = []
        for k in keys:
            g = G[u][v][k]["geometry"]
            if any(g.hausdorff_distance(G[u][v][j]["geometry"]) < tol_m for j in kept):
                G.remove_edge(u, v, k)
            else:
                kept.append(k)


def contract_degree2(G: nx.MultiGraph, keep: set[int]) -> None:
    changed = True
    while changed:
        changed = False
        for n in list(G.nodes):
            if n in keep or G.degree(n) != 2:
                continue
            incident = list(G.edges(n, data=True))
            if len(incident) != 2:
                continue
            (_, a, da), (_, b, db) = incident
            if n in (a, b) or a == b:
                continue
            geom = _join(da["geometry"], db["geometry"], G.nodes[a], G.nodes[b])
            merged = {
                "geometry": geom, "length_m": da["length_m"] + db["length_m"],
                "trail_ids": sorted(set(da["trail_ids"]) | set(db["trail_ids"])),
                "sources": da["sources"] | db["sources"],
                "names": _sum_dicts(da["names"], db["names"]),
                "surfaces": _sum_dicts(da["surfaces"], db["surfaces"]),
            }
            G.remove_node(n)
            G.add_edge(a, b, **merged)
            changed = True


def _join(g1: LineString, g2: LineString, a: dict, b: dict) -> LineString:
    merged = shapely.line_merge(MultiLineString([g1, g2]))
    if merged.geom_type != "LineString":
        c1, c2 = list(g1.coords), list(g2.coords)
        if Point(c1[0]).distance(Point(a["x"], a["y"])) > Point(c1[-1]).distance(Point(a["x"], a["y"])):
            c1 = c1[::-1]
        if Point(c2[-1]).distance(Point(b["x"], b["y"])) > Point(c2[0]).distance(Point(b["x"], b["y"])):
            c2 = c2[::-1]
        merged = LineString(c1 + c2[1:])
    return merged


def _sum_dicts(d1: dict, d2: dict) -> dict:
    out = dict(d1)
    for k, v in d2.items():
        out[k] = out.get(k, 0.0) + v
    return out
