from __future__ import annotations

import dataclasses
import json
import logging
import os
import platform
import random
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch

REPO = Path(__file__).resolve().parents[2]
VISION = REPO / "research" / "vision"
CONFIG_DIR = VISION / "config"
RAW_INAT = REPO / "data" / "raw" / "inat"
PROCESSED = REPO / "data" / "processed" / "vision"
MODELS = REPO / "data" / "models" / "vision"
MA_TOWNS = REPO / "data" / "external" / "regional" / "ma_towns_generalized.geojson"

INDEX_PATH = PROCESSED / "index.parquet"
IMAGE_CACHE = PROCESSED / "images320"
FEATURES = PROCESSED / "features"
PREDICTIONS = PROCESSED / "predictions"

MAX_MPS_BATCH = 256

GROUPS = ("target", "lookalike", "invasive_other", "native_background")
HARM_GROUPS = ("lookalike", "native_background")
SPLITS = ("train", "val", "cal", "test")
HARD_CLASSES = ("oriental_bittersweet", "american_bittersweet", "tree_of_heaven", "staghorn_sumac", "smooth_sumac",
                "black_walnut", "white_ash", "slf_egg_mass", "spongy_moth_egg_mass", "burning_bush",
                "highbush_blueberry", "virginia_creeper")
FALL_PAIR = ("burning_bush", "highbush_blueberry", "virginia_creeper")
FALL_DOY = (258, 334)

log = logging.getLogger("understory.vision")


@dataclass(frozen=True)
class ClassRegistry:
    keys: tuple[str, ...]
    groups: tuple[str, ...]
    taxon_ids: tuple[int, ...]
    life_stage_term: tuple[int | None, ...]

    @classmethod
    def load(cls, path: Path = CONFIG_DIR / "classes.json") -> "ClassRegistry":
        cfg = json.loads(path.read_text())
        rows = cfg["classes"]
        return cls(
            keys=tuple(r["key"] for r in rows),
            groups=tuple(r["group"] for r in rows),
            taxon_ids=tuple(int(r["taxon_id"]) for r in rows),
            life_stage_term=tuple(r.get("term_value_id") for r in rows),
        )

    def __len__(self) -> int:
        return len(self.keys)

    @property
    def group_ids(self) -> np.ndarray:
        return np.array([GROUPS.index(g) for g in self.groups], dtype=np.int64)

    def mask(self, *groups: str) -> np.ndarray:
        return np.isin(np.array(self.groups), groups)

    @property
    def target_mask(self) -> np.ndarray:
        return self.mask("target")

    @property
    def harm_mask(self) -> np.ndarray:
        return self.mask(*HARM_GROUPS)


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def check_batch(batch_size: int) -> int:
    if not 1 <= batch_size <= MAX_MPS_BATCH:
        raise ValueError(f"batch size {batch_size} outside [1, {MAX_MPS_BATCH}] (MPS buffer limit)")
    return batch_size


def device() -> torch.device:
    if override := os.environ.get("UNDERSTORY_VISION_DEVICE"):
        return torch.device(override)
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def setup_logging(log_file: Path | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )


def environment_info() -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=False,
        ).stdout.strip() or None
    except OSError:
        commit = None
    return {
        "python": platform.python_version(),
        "torch": torch.__version__,
        "platform": platform.platform(),
        "git_commit": commit,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def start_run(run_dir: Path, config: Any) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    cfg = dataclasses.asdict(config) if dataclasses.is_dataclass(config) else dict(config)
    write_json(run_dir / "config.json", {"config": cfg, "environment": environment_info()})
    setup_logging(run_dir / "log.txt")
    log.info("run dir %s", run_dir)
    log.info("config %s", json.dumps(cfg, default=str))
    return run_dir


def save_checkpoint(path: Path, **state: Any) -> None:
    tmp = path.with_suffix(".tmp")
    torch.save(state, tmp)
    tmp.replace(path)


def load_checkpoint(path: Path) -> dict[str, Any]:
    return torch.load(path, map_location="cpu", weights_only=True)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=_json_default) + "\n")


def _json_default(o: Any) -> Any:
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(f"not JSON serialisable: {type(o)}")
