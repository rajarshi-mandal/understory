from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, Point, shape

import understory_sim as us
from common import LEX, PLANT_SPECIES
from routing import TrailNetwork

TO_26986 = Transformer.from_crs("EPSG:4326", "EPSG:26986", always_xy=True)

EFFORT = {
    "off_trail_speed_mps": 0.5,
    "visible_within_m": 30.0,
}

REAL_CREWS = {
    "3v-1lic-2h": {"volunteers": 3, "licensed": 1, "minutes": 120},
    "3v-1lic-3h": {"volunteers": 3, "licensed": 1, "minutes": 180},
    "5v-2lic-2h": {"volunteers": 5, "licensed": 2, "minutes": 120},
    "5v-2lic-3h": {"volunteers": 5, "licensed": 2, "minutes": 180},
    "8v-2lic-2h": {"volunteers": 8, "licensed": 2, "minutes": 120},
    "8v-2lic-3h": {"volunteers": 8, "licensed": 2, "minutes": 180},
}

API_TASK_POLICY = Path(__file__).resolve().parents[2] / "services" / "api" / "understory_api" / "config" / "task_policy.json"
REMOVAL_METHODS = {"herbicide_licensed": "treat", "cut": "cut", "hand_pull": "pull"}
SHARED_FOOTPRINT = 0.5


def shared_footprints(patches: list[dict], methods: dict[str, str], min_share: float = SHARED_FOOTPRINT) -> list[list[str]]:
    spots: list[list[dict]] = []

    def shares(a: dict, b: dict) -> bool:
        if a["species"] != b["species"] or methods.get(a["id"], "cut") != methods.get(b["id"], "cut"):
            return False
        smaller = min(len(a["cells"]), len(b["cells"]))
        return smaller > 0 and len(np.intersect1d(a["cells"], b["cells"])) >= min_share * smaller

    for patch in sorted(patches, key=lambda p: p["id"]):
        spot = next((s for s in spots if all(shares(patch, other) for other in s)), None)
        if spot is None:
            spots.append([patch])
        else:
            spot.append(patch)
    return [[p["id"] for p in s] for s in spots if len(s) > 1]


def round_trips_min(loads: int, metres: float, speed_mps: float) -> float:
    return loads * 2.0 * metres / speed_mps / 60.0


def max_workers(species_cap: int, area: float, m2_per_worker: float) -> int:
    return min(species_cap, max(2, math.ceil(area / m2_per_worker - 1e-9)))


def api_task(policy: dict, species: str, area: float, height_m, fruiting, access_min: float, offtrail_m: float,
             trail_m: float) -> dict:
    default = policy.get("default", {})
    rule = policy.get("species", {}).get(species, default)
    skill = rule.get("required_skill")
    rate = float(rule.get("min_per_m2", default.get("min_per_m2", 0.8)))
    mature, seedling = rule.get("mature"), rule.get("seedling")
    if mature and ((height_m is not None and height_m >= float(mature.get("height_m_at_least", math.inf)))
                   or (mature.get("or_fruiting") and fruiting is True)):
        skill, rate = mature.get("required_skill", skill), float(mature.get("min_per_m2", rate))
    if seedling and height_m is not None and height_m < float(seedling.get("height_m_below", 0)):
        skill, rate = seedling.get("required_skill", skill), float(seedling.get("min_per_m2", rate))
    handling = float(rule["fixed_min"]) if "fixed_min" in rule else \
        float(rule.get("setup_min", default.get("setup_min", 10))) + rate * area
    haul = rule.get("haul")
    loads = math.ceil(area / float(haul["m2_per_load"]) - 1e-9) if haul else 0
    drag = round_trips_min(loads, offtrail_m, float(policy.get("offtrail_carry_speed_mps", 0.3)))
    carry = round_trips_min(loads, trail_m, float(policy.get("carry_speed_mps", 0.8)))
    effort = round(max(float(policy.get("min_effort_person_min", 5)), handling + drag), 1)
    cap = int(rule.get("max_workers", default.get("max_workers", 3)))
    loading = loads * float(haul["dumpster_min_per_load"]) if haul else 0.0
    return {"required_skill": skill, "removal_method": REMOVAL_METHODS.get(skill or "", "cut"),
            "access_min": round(access_min, 1), "effort_person_min": effort, "handling_min": round(handling, 1),
            "drag_person_min": round(drag, 1), "haul_loads": loads, "carry_person_min": round(carry, 1),
            "max_workers": max_workers(cap, area, float(policy.get("m2_per_worker", 5.0))),
            "dumpster_person_min": round(carry + loading, 1) if haul else 0.0}


def read_bundle(pid: str, habitat_source: str = "rules") -> dict:
    if not hasattr(us, "load_property"):
        raise RuntimeError(f"this understory_sim build has no load_property (habitat source {habitat_source!r})")
    out = us.load_property(pid, str(LEX), source=habitat_source)
    out["habitat_species_sources"] = out.get("species_sources")
    return out


class Instance:
    def __init__(self, fc: dict, effort: dict | str | None = None, trailhead: str | None = None,
                 habitat_source: str = "rules"):
        self.fc = fc
        self.meta = fc.get("metadata", {})
        self.pid = self.meta["property_id"]
        self.scenario_id = self.meta.get("scenario_id", "map")
        self.policy = json.loads(API_TASK_POLICY.read_text()) if effort == "api" else None
        self.effort = copy.deepcopy(EFFORT if effort in (None, "api") else effort)
        if self.policy:
            self.effort["off_trail_speed_mps"] = float(self.policy.get("offtrail_speed_mps", 0.5))
        default_area = float(self.policy.get("default_area_m2", 25.0)) if self.policy else 25.0
        self.habitat_source = habitat_source
        bundle = read_bundle(self.pid, habitat_source)
        self.habitat_species_sources = bundle.get("habitat_species_sources")
        self.grid = bundle["grid"]
        self.habitat = {s: bundle["habitat"][s] for s in PLANT_SPECIES}
        self.water = bundle["water"]
        self.net = TrailNetwork(self.pid, trailhead)
        self.trail_lines = self._trail_lines()

        self.patches: dict[str, dict] = {}
        for f in fc["features"]:
            p = f["properties"]
            g = shape(f["geometry"])
            c = g if g.geom_type == "Point" else g.centroid
            x, y = TO_26986.transform(c.x, c.y)
            area = p.get("area_m2")
            self.patches[p["id"]] = {
                "id": p["id"], "species": p["species"], "x": float(x), "y": float(y),
                "area_m2": float(area) if area is not None else default_area,
                "area_source": "measured" if area is not None and not p.get("area_imputed") else
                               ("default" if area is None else "imputed"),
                "removable": bool(p.get("removable", True)), "origin": p.get("origin", p.get("source")),
                "simulated": bool(p.get("simulated", False)), "height_m": p.get("height_m"),
                "fruiting": (p.get("phenology") or {}).get("fruiting"),
            }
        self.candidates = [k for k, v in self.patches.items() if v["removable"]]
        self.background = [k for k, v in self.patches.items() if not v["removable"]]
        self.tasks = {k: self._task(self.patches[k]) for k in self.candidates}
        self._sim_cache: dict[str, list[dict]] = {}
        raw = {p["id"]: p for p in us.patches_from_geojson(json.dumps(self.fc), self.grid)}
        self.spots = shared_footprints([raw[k] for k in self.candidates],
                                       {k: self.tasks[k].get("removal_method", "cut") for k in self.candidates})
        self._spot_of = {s[0]: s for s in self.spots}
        absorbed = {k for s in self.spots for k in s[1:]}
        for spot in self.spots:
            self.tasks[spot[0]] = self._spot_task(spot)
        for k in absorbed:
            del self.tasks[k]
        self.candidates = [k for k in self.candidates if k not in absorbed]

    def _trail_lines(self):
        lines = []
        for e in self.net.edges:
            coords = e.get("geometry", {}).get("coordinates") if e.get("geometry") else None
            if not coords:
                a, b = self.net.nodes[e["from"]], self.net.nodes[e["to"]]
                lines.append(LineString([(a["x"], a["y"]), (b["x"], b["y"])]))
                continue
            xy = np.column_stack(TO_26986.transform(*np.asarray(coords)[:, :2].T))
            lines.append(LineString(xy))
        return MultiLineString(lines)

    def _task(self, p: dict) -> dict:
        node, off_m = self.net.nearest_node(p["x"], p["y"])
        r = float(np.sqrt(p["area_m2"] / np.pi))
        edge_to_trail = max(self.trail_lines.distance(Point(p["x"], p["y"])) - r, 0.0)
        e = self.effort
        access = 2.0 * off_m / e["off_trail_speed_mps"] / 60.0
        to_dumpster_m = self.net.walk_meters(node, self.net.trailhead)
        task = {
            "patch_id": p["id"], "species": p["species"], "node_id": node,
            "off_trail_m": round(off_m, 1), "trail_distance_m": round(edge_to_trail, 1),
            "visible_from_trail": edge_to_trail <= e["visible_within_m"],
            "area_m2": p["area_m2"], "area_source": p["area_source"],
            "walk_from_trailhead_s": self.net.walk_seconds(self.net.trailhead, node),
            "to_dumpster_m": round(to_dumpster_m, 1),
        }
        if self.policy:
            task.update(api_task(self.policy, p["species"], p["area_m2"], p["height_m"], p["fruiting"], access,
                                 off_m, to_dumpster_m))
            return task

    def members(self, k: str) -> list[str]:
        return list(self._spot_of.get(k, [k]))

    def _spot_task(self, spot: list[str]) -> dict:
        parts = [self.patches[k] for k in spot]
        nearest = min(spot, key=lambda k: self.tasks[k]["off_trail_m"])
        sources = [p["area_source"] for p in parts]
        task = self._task({**self.patches[nearest], "id": spot[0], "area_m2": sum(p["area_m2"] for p in parts),
                           "area_source": next(s for s in ("default", "imputed", "measured") if s in sources)})
        task["patch_ids"] = list(spot)
        return task

    def removal_methods(self) -> dict[str, str]:
        return {k: t["removal_method"] for k, t in self.tasks.items() if "removal_method" in t}

    def sim_patches(self, catalog: us.SpeciesCatalog | None = None) -> list[dict]:
        if catalog is None and "nominal" in self._sim_cache:
            return self._sim_cache["nominal"]
        kw = {"catalog": catalog} if catalog is not None else {}
        raw = us.patches_from_geojson(json.dumps(self.fc), self.grid, **kw)
        by_id = {p["id"]: p for p in raw}
        out = []
        for k in self.candidates:
            parts = [by_id[m] for m in self.members(k)]
            out.append(parts[0] if len(parts) == 1 else
                       {**parts[0], "cells": np.unique(np.concatenate([q["cells"] for q in parts])),
                        "adults_per_cell": max(q["adults_per_cell"] for q in parts)})
        for s in PLANT_SPECIES:
            bg = [by_id[k] for k in self.background if self.patches[k]["species"] == s]
            if bg:
                cells = np.unique(np.concatenate([p["cells"] for p in bg]))
                out.append({"id": f"bg-{s}", "species": s, "cells": cells, "adults_per_cell": bg[0]["adults_per_cell"]})
        if catalog is None:
            self._sim_cache["nominal"] = out
        return out

    def task_list(self, ids=None) -> list[dict]:
        ids = self.candidates if ids is None else ids
        return [self.tasks[k] for k in ids]

    def total_effort_person_min(self) -> float:
        return float(sum(t["effort_person_min"] for t in self.tasks.values()))

    def summary(self) -> dict:
        species = {}
        for k in self.candidates:
            s = self.patches[k]["species"]
            species[s] = species.get(s, 0) + 1
        return {
            "property_id": self.pid, "scenario_id": self.scenario_id, "habitat_source": self.habitat_source,
            "habitat_species_sources": self.habitat_species_sources,
            "candidates": len(self.candidates), "spots": self.spots,
            "background": len(self.background), "candidates_by_species": species,
            "candidate_area_m2": round(sum(self.patches[m]["area_m2"] for k in self.candidates
                                           for m in self.members(k)), 1),
            "total_effort_person_min": round(self.total_effort_person_min(), 1), "trailhead": self.net.trailhead,
            "trail_nodes": len(self.net.ids), "trail_km": round(self.net.total_length_m / 1000, 2),
            "visible_candidates": sum(1 for t in self.tasks.values() if t["visible_from_trail"]),
            "median_off_trail_m": float(np.median([t["off_trail_m"] for t in self.tasks.values()])) if self.tasks else None,
        }
