from __future__ import annotations

from planner_client import build_request, selected, solve
from routing import PGroup, append_in_order, make_tasks, plan_patch_ids, prefilter


def timefold(inst, crew, values: dict[str, float], tag: str, task_ids=None, solve_seconds: float = 5.0,
             groups: list[PGroup] | None = None) -> dict:
    req = build_request(inst, crew, values, task_ids=task_ids, solve_seconds=solve_seconds, groups=groups)
    resp = solve(req, tag=tag)
    return {"selected": selected(resp), "response": resp}


def steward(inst, groups: list[PGroup]) -> dict:
    visible = [k for k in inst.candidates if inst.tasks[k]["visible_from_trail"]]
    tasks = prefilter(groups, make_tasks(inst.task_list(visible), {k: 0.0 for k in visible}), inst.net)
    sizes_known = any(inst.patches[k].get("area_source", "imputed") != "default" for k in visible)
    if sizes_known:
        order = sorted(tasks, key=lambda t: (-inst.patches[t.patch_id]["area_m2"], t.patch_id))
    else:
        order = sorted(tasks, key=lambda t: (inst.tasks[t.patch_id]["walk_from_trailhead_s"],
                                             inst.tasks[t.patch_id]["off_trail_m"], t.patch_id))
    plan = append_in_order(groups, order, inst.net)
    return {"selected": plan_patch_ids(plan), "plan": [[t.patch_id for t in r] for r in plan],
            "visible_candidates": len(visible), "order": "biggest first" if sizes_known else
            "trail order (no sizes recorded: biggest-first not computable)"}
