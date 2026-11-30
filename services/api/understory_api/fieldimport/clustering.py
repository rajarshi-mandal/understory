from __future__ import annotations

import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

EARTH_RADIUS_M = 6_371_008.8


@dataclass(frozen=True, eq=False)
class Shot:
    key: str
    t: float | None
    lat: float | None = None
    lon: float | None = None
    name: str = ""
    stream: str = ""
    embedding: np.ndarray | None = None


@dataclass(frozen=True)
class ClusterParams:
    max_gap_s: float = 45.0
    short_gap_s: float = 15.0
    max_jump_m: float = 6.0
    split_similarity: float = 0.87
    keep_similarity: float = 0.9
    bridge_min_photos: int = 3
    max_gap_no_gps_s: float = 10.0


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def median_fix(fixes: Iterable[tuple[float, float]]) -> tuple[float, float] | None:
    points = list(fixes)
    if not points:
        return None
    return statistics.median(p[0] for p in points), statistics.median(p[1] for p in points)


def spread_m(fixes: Sequence[tuple[float, float]]) -> float:
    centre = median_fix(fixes)
    if centre is None:
        return 0.0
    return max(distance_m(centre[0], centre[1], lat, lon) for lat, lon in fixes)


def best_similarity(group: Sequence[Shot], shot: Shot) -> float | None:
    if shot.embedding is None:
        return None
    others = [s.embedding for s in group if s.embedding is not None]
    if not others:
        return None
    return float(np.max(np.stack(others) @ shot.embedding))


def joins(group: Sequence[Shot], shot: Shot, params: ClusterParams) -> bool:
    assert shot.t is not None and group[-1].t is not None
    gap = shot.t - group[-1].t
    if gap > params.max_gap_s:
        return False
    similarity = best_similarity(group, shot)
    if similarity is not None:
        if similarity < params.split_similarity:
            return False
        if gap > params.short_gap_s and (similarity < params.keep_similarity or len(group) < params.bridge_min_photos):
            return False
    elif gap > params.short_gap_s:
        return False
    centre = median_fix((s.lat, s.lon) for s in group if s.lat is not None and s.lon is not None)
    if shot.lat is not None and shot.lon is not None and centre is not None:
        return distance_m(centre[0], centre[1], shot.lat, shot.lon) <= params.max_jump_m
    return similarity is not None or gap <= params.max_gap_no_gps_s


def cluster_stream(shots: Sequence[Shot], params: ClusterParams) -> list[list[Shot]]:
    groups: list[list[Shot]] = []
    for shot in sorted(shots, key=lambda s: (s.t, s.name, s.key)):
        if groups and joins(groups[-1], shot, params):
            groups[-1].append(shot)
        else:
            groups.append([shot])
    return groups


def cluster(shots: Iterable[Shot], params: ClusterParams | None = None) -> list[list[str]]:
    params = params or ClusterParams()
    streams: dict[str, list[Shot]] = defaultdict(list)
    untimed: list[Shot] = []
    for shot in shots:
        (untimed if shot.t is None else streams[shot.stream]).append(shot)
    groups = [g for stream in streams.values() for g in cluster_stream(stream, params)]
    groups.sort(key=lambda g: (g[0].t, g[0].stream, g[0].name))
    untimed.sort(key=lambda s: (s.stream, s.name, s.key))
    return [[s.key for s in g] for g in groups] + [[s.key] for s in untimed]
