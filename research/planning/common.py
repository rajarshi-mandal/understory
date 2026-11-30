from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEX = ROOT / "data" / "processed" / "lexington"
OUT = ROOT / "data" / "processed" / "planning"
PLANNER_RUN = ROOT / "services" / "planner" / "run.sh"

PLANT_SPECIES = ("oriental_bittersweet", "burning_bush", "knotweed", "tree_of_heaven")

SCENARIO_LABEL = "simulated scenario"

PROPERTY_LABELS = {"wright-farm": "Wright Farm", "turning-mill-pond": "Turning Mill Pond", "hayden-woods": "Hayden Woods"}


def java_round(x: float) -> int:
    return int(math.floor(x + 0.5))


def stable_hash(obj) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def write_json(obj, path: Path, indent: int | None = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=indent, default=_json_default) + "\n")
    tmp.replace(path)


def _json_default(o):
    import numpy as np

    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    if isinstance(o, Path):
        return str(o.relative_to(ROOT)) if o.is_relative_to(ROOT) else str(o)
    raise TypeError(f"not JSON serializable: {type(o)}")


def rel(path: Path) -> str:
    path = Path(path)
    return str(path.relative_to(ROOT)) if path.is_absolute() and path.is_relative_to(ROOT) else str(path)


def sim_fingerprint() -> dict:
    import understory_sim as us
    import understory_sim._core as core

    so = Path(core.__file__)
    params = hashlib.sha256(us.default_species_params_json().encode()).hexdigest()[:12]
    return {"module_sha256": hashlib.sha256(so.read_bytes()).hexdigest()[:16], "module": so.name,
            "species_params_sha256": params}

