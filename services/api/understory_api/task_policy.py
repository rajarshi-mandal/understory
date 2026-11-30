from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .contracts import SKILLS, Patch, RemovalMethod

REMOVAL_METHODS: dict[str, RemovalMethod] = {"herbicide_licensed": "treat", "cut": "cut", "hand_pull": "pull"}
MIN_WORKERS = 2


@dataclass(frozen=True)
class TaskEstimate:
    required_skill: str | None
    handling_min: float
    area_m2: float
    area_source: Literal["measured", "polygon", "default"]
    policy_value_m2: float
    max_workers: int
    haul_loads: int
    dumpster_person_min: float


class TaskPolicy:
    def __init__(self, document: dict[str, Any]):
        self.document = document
        self.default_area_m2 = float(document.get("default_area_m2", 25.0))
        self.offtrail_speed_mps = float(document.get("offtrail_speed_mps", 0.5))
        self.carry_speed_mps = float(document.get("carry_speed_mps", 0.8))
        self.offtrail_carry_speed_mps = float(document.get("offtrail_carry_speed_mps", 0.3))
        self.m2_per_worker = float(document.get("m2_per_worker", 5.0))
        self.min_effort_person_min = float(document.get("min_effort_person_min", 5))
        self.species: dict[str, dict[str, Any]] = document.get("species", {})
        self.default: dict[str, Any] = document.get("default", {})
        self._validate()

    @classmethod
    def load(cls, path: Path) -> TaskPolicy:
        return cls(json.loads(Path(path).read_text()))

    def _validate(self) -> None:
        positive = (self.default_area_m2, self.offtrail_speed_mps, self.carry_speed_mps,
                    self.offtrail_carry_speed_mps, self.m2_per_worker)
        if min(positive) <= 0 or self.min_effort_person_min < 0:
            raise ValueError("task policy: areas, speeds and m2_per_worker must be positive")
        rules = [("default", self.default), *self.species.items()]
        for name, rule in rules:
            for variant in (rule, rule.get("mature", {}), rule.get("seedling", {})):
                skill = variant.get("required_skill")
                if skill is not None and skill not in SKILLS:
                    raise ValueError(f"task policy: {name}: unknown skill {skill!r} (expected one of {SKILLS})")
                for key in ("setup_min", "min_per_m2", "fixed_min", "value_m2"):
                    if key in variant and not float(variant[key]) >= 0:
                        raise ValueError(f"task policy: {name}.{key} must be >= 0")
            if "max_workers" in rule and int(rule["max_workers"]) < 1:
                raise ValueError(f"task policy: {name}.max_workers must be at least 1")
            haul = rule.get("haul")
            if haul is not None and not (float(haul.get("m2_per_load", 0)) > 0
                                         and float(haul.get("dumpster_min_per_load", 0)) >= 0):
                raise ValueError(f"task policy: {name}.haul needs m2_per_load > 0 and dumpster_min_per_load >= 0")

    def rule(self, species: str) -> dict[str, Any]:
        return self.species.get(species, self.default)

    def estimate(self, patch: Patch, polygon_area_m2: float | None) -> TaskEstimate:
        if patch.area_m2 is not None:
            area, area_source = float(patch.area_m2), "measured"
        elif polygon_area_m2 is not None and polygon_area_m2 > 0:
            area, area_source = float(polygon_area_m2), "polygon"
        else:
            area, area_source = self.default_area_m2, "default"

        rule = self.rule(patch.species)
        skill = rule.get("required_skill")
        rate = float(rule.get("min_per_m2", self.default.get("min_per_m2", 0.8)))
        mature = rule.get("mature")
        if mature and (
            (patch.height_m is not None and patch.height_m >= float(mature.get("height_m_at_least", math.inf)))
            or (mature.get("or_fruiting") and patch.phenology.fruiting is True)
        ):
            skill = mature.get("required_skill", skill)
            rate = float(mature.get("min_per_m2", rate))
        seedling = rule.get("seedling")
        if seedling and patch.height_m is not None and patch.height_m < float(seedling.get("height_m_below", 0)):
            skill = seedling.get("required_skill", skill)
            rate = float(seedling.get("min_per_m2", rate))

        if "fixed_min" in rule:
            handling = float(rule["fixed_min"])
        else:
            handling = float(rule.get("setup_min", self.default.get("setup_min", 10))) + rate * area
        value = float(rule.get("value_m2", self.default.get("value_m2", 0.0)))
        species_max = int(rule.get("max_workers", self.default.get("max_workers", 3)))
        max_workers = min(species_max, max(MIN_WORKERS, math.ceil(area / self.m2_per_worker - 1e-9)))
        haul = rule.get("haul")
        loads = math.ceil(area / float(haul["m2_per_load"]) - 1e-9) if haul else 0
        dumpster = loads * float(haul["dumpster_min_per_load"]) if haul else 0.0
        return TaskEstimate(skill, handling, area, area_source, value, max_workers, loads, dumpster)

    def combine(self, species: str, estimates: list[TaskEstimate]) -> TaskEstimate:
        if len(estimates) == 1:
            return estimates[0]
        rule = self.rule(species)
        area = sum(e.area_m2 for e in estimates)
        setup = 0.0 if "fixed_min" in rule else float(rule.get("setup_min", self.default.get("setup_min", 10)))
        handling = sum(e.handling_min for e in estimates) - setup * (len(estimates) - 1)
        species_max = int(rule.get("max_workers", self.default.get("max_workers", 3)))
        haul = rule.get("haul")
        loads = math.ceil(area / float(haul["m2_per_load"]) - 1e-9) if haul else 0
        sources = [e.area_source for e in estimates]
        source = next(s for s in ("default", "polygon", "measured") if s in sources)
        return TaskEstimate(estimates[0].required_skill, handling, area, source,
                            sum(e.policy_value_m2 for e in estimates),
                            min(species_max, max(MIN_WORKERS, math.ceil(area / self.m2_per_worker - 1e-9))),
                            loads, loads * float(haul["dumpster_min_per_load"]) if haul else 0.0)

    def drag_person_min(self, estimate: TaskEstimate, offtrail_m: float) -> float:
        return estimate.haul_loads * 2.0 * offtrail_m / self.offtrail_carry_speed_mps / 60.0

    def carry_person_min(self, estimate: TaskEstimate, trail_m: float) -> float:
        return estimate.haul_loads * 2.0 * trail_m / self.carry_speed_mps / 60.0

    def effort_person_min(self, estimate: TaskEstimate, haul_min: float) -> float:
        return round(max(self.min_effort_person_min, estimate.handling_min + haul_min), 1)

    def removal_method(self, patch: Patch) -> RemovalMethod:
        return REMOVAL_METHODS.get(self.estimate(patch, None).required_skill or "", "cut")
