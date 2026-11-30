from __future__ import annotations

import json
import os
import subprocess

from common import OUT, PLANNER_RUN, stable_hash, write_json
from routing import PGroup, volunteer_skills

CACHE = OUT / "planner"
SKILLS = ["hand_pull", "cut"]
JAVA_OPTS = os.environ.get("UNDERSTORY_PLANNER_JAVA_OPTS", "-XX:ActiveProcessorCount=2 -Xmx2g")


def build_request(inst, crew: dict, values: dict[str, float], task_ids: list[str] | None = None,
                  solve_seconds: float = 5.0, groups: list[PGroup] | None = None) -> dict:
    ids = inst.candidates if task_ids is None else list(task_ids)
    tasks = []
    for k in ids:
        t = inst.tasks[k]
        task = {"patch_id": k, "species": t["species"], "node_id": t["node_id"], "access_min": t["access_min"],
                "effort_person_min": t["effort_person_min"], "max_workers": t["max_workers"],
                "dumpster_person_min": t["dumpster_person_min"],
                "value_m2": round(max(float(values.get(k, 0.0)), 0.0), 3)}
        if t.get("required_skill"):
            task["required_skill"] = t["required_skill"]
        tasks.append(task)
    request = {
        "property_ids": [inst.pid],
        "objective": "prevented_spread",
        "minutes_available": crew["minutes"],
        "solve_seconds": solve_seconds,
        "volunteers": [{"id": f"v{i + 1}", "name": f"Volunteer {i + 1}",
                        "skills": sorted(volunteer_skills(crew, i)) if "licensed" in crew else SKILLS,
                        "start_node": inst.net.trailhead} for i in range(crew["volunteers"])],
        "tasks": tasks,
        "graph": inst.net.planner_graph(),
    }
    if groups is not None:
        request["grouping"] = {"groups": [{"id": g.id, "volunteer_ids": list(g.members)} for g in groups]}
    return request


def solve(request: dict, tag: str = "") -> dict:
    key = stable_hash(request)
    folder = CACHE / (tag or "misc")
    resp_path = folder / f"{key}.response.json"
    if resp_path.exists():
        return json.loads(resp_path.read_text())
    req_path = folder / f"{key}.request.json"
    write_json(request, req_path, indent=None)
    env = dict(os.environ, JAVA_OPTS=JAVA_OPTS)
    proc = subprocess.run([str(PLANNER_RUN), "solve", str(req_path)], capture_output=True, text=True, env=env,
                          timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"planner failed ({proc.returncode}): {proc.stderr[-2000:]}")
    response = json.loads(proc.stdout)
    write_json(response, resp_path, indent=None)
    return response


def selected(response: dict) -> list[str]:
    return list(response["selected_patch_ids"])
