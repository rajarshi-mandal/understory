from __future__ import annotations

import time
from pathlib import Path

import numpy as np

import methods as M
from common import sim_fingerprint, write_json
from instance import REAL_CREWS, Instance
from objective import SimObjective, score_scenarios
from routing import groups_from_response


def response_routes(resp: dict) -> list[list[str]]:
    return [[s["patch_id"] for s in r["stops"]] for r in resp["routes"]]


def run_crew(inst, obj, crew_name: str, V: dict[str, float], settings: dict, tag: str,
             crew: dict) -> dict:
    t0 = time.perf_counter()
    out: dict[str, dict] = {}
    detail: dict[str, dict] = {}

    a = M.timefold(inst, crew, V, tag=f"{tag}/{crew_name}/a")
    out["timefold_additive"] = {"selected": a["selected"], "routes": response_routes(a["response"]),
                                "planner_metrics": a["response"]["metrics"]}
    groups = groups_from_response(a["response"], crew, inst.net.trailhead)
    detail["groups"] = {"members": [list(g.members) for g in groups],
                        "options": a["response"]["day"]["grouping"]["options"]}

    s = M.steward(inst, groups)
    out["steward"] = {"selected": s["selected"], "routes": s["plan"]}
    detail["steward"] = {"visible_candidates": s["visible_candidates"], "order": s["order"]}

    return score_real(obj, crew, out, detail, settings, t0)


def score_real(obj, crew, out: dict, detail: dict, settings: dict, t0: float) -> dict:
    sets = {m: r["selected"] for m, r in out.items()}
    nominal = score_scenarios(obj, sets, settings["n_eval"], settings["eval_seed"])
    for m, r in out.items():
        S = r["selected"]
        r["n"] = len(S)
        r["F_eval_sims"] = nominal[m].tolist()
        r["F_eval_m2"] = float(nominal[m].mean())
        r["F_eval_se"] = float(nominal[m].std(ddof=1) / np.sqrt(len(nominal[m])))
    return {"crew": crew, "budget_person_min": crew["volunteers"] * crew["minutes"], "methods": out,
            "detail": detail, "A0_eval_sims": nominal["_A0"].tolist(),
            "seconds": round(time.perf_counter() - t0, 1)}


REAL_SETTINGS = {"m_opt": 64, "n_eval": 400, "eval_seed": 9101}


def run_real(fc: dict, n_threads: int = 4, out_path: Path | None = None, habitat_source: str = "best") -> dict:
    inst = Instance(fc, effort="api", habitat_source=habitat_source)
    settings = dict(REAL_SETTINGS)
    obj = SimObjective(inst, n_threads=n_threads, m_opt=settings["m_opt"])
    t0 = time.perf_counter()
    V = obj.marginals(())
    result = {"instance": inst.summary(), "label": fc.get("metadata", {}).get("label"),
              "source": fc.get("metadata", {}).get("source_path"), "settings": settings | {"opt_seed": obj.opt_seed},
              "A0_opt_m2": obj.area(()), "standalone_m2": V, "sim_build": sim_fingerprint(), "tasks": inst.tasks,
              "crews": {}}
    tag = f"real/{inst.scenario_id}"
    for crew_name, crew in REAL_CREWS.items():
        result["crews"][crew_name] = run_crew(inst, obj, crew_name, V, settings, tag=tag, crew=crew)
        result["sim_stats"] = obj.stats
        result["seconds"] = round(time.perf_counter() - t0, 1)
        if out_path:
            write_json(result, out_path, indent=None)
        ms = result["crews"][crew_name]["methods"]
        print(f"{inst.scenario_id} {crew_name}: " + ", ".join(f"{k}={v['F_eval_m2']:.0f}" for k, v in ms.items()),
              flush=True)
    return result
