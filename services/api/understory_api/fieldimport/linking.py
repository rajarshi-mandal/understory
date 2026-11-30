from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from .clustering import distance_m


@dataclass(frozen=True)
class LinkNode:
    group_id: str
    import_id: str
    plant_id: str
    session: str | None
    start_t: float | None
    lat: float | None
    lon: float | None
    species: str | None


@dataclass(frozen=True)
class LinkSuggestion:
    group_id: str
    plant_id: str
    distance_m: float


def suggest_links(targets: Sequence[LinkNode], pool: Sequence[LinkNode], radius_m: float) -> dict[str, LinkSuggestion]:
    sessions_of: dict[str, set[tuple[str, str | None]]] = defaultdict(set)
    by_species: dict[str, list[LinkNode]] = defaultdict(list)
    for node in pool:
        sessions_of[node.plant_id].add((node.group_id, node.session))
        if node.lat is not None and node.lon is not None and node.species and node.start_t is not None:
            by_species[node.species].append(node)
    out: dict[str, LinkSuggestion] = {}
    for g in targets:
        if g.lat is None or g.lon is None or not g.species or g.start_t is None:
            continue
        best: LinkSuggestion | None = None
        for h in by_species.get(g.species, ()):
            if h.plant_id == g.plant_id or h.start_t >= g.start_t:
                continue
            if h.session == g.session and h.import_id == g.import_id:
                continue
            if any(s == g.session and gid != g.group_id for gid, s in sessions_of[h.plant_id]):
                continue
            d = distance_m(g.lat, g.lon, h.lat, h.lon)
            if d <= radius_m and (best is None or d < best.distance_m):
                best = LinkSuggestion(group_id=h.group_id, plant_id=h.plant_id, distance_m=round(d, 1))
        if best is not None:
            out[g.group_id] = best
    return out
