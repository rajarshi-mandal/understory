from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser().resolve() if value else default


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    return int(value) if value else default


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    return float(value) if value else default


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    runtime_dir: Path
    database_url: str
    planner_url: str
    task_policy_path: Path
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")
    warm_cache: bool = True
    habitat_source: str = "auto"
    value_sims: int = 64
    eval_sims: int = 64
    sim_workers: int = field(default_factory=lambda: max(1, (os.cpu_count() or 2) - 1))

    field_photos_root: Path | None = None
    import_threads: int = 4
    import_zoom_gate: bool = False
    folder_import: bool = True
    cluster_short_gap_s: float = 15.0
    cluster_jump_m: float = 6.0
    cluster_split_similarity: float = 0.87
    cluster_gap_s: float = 45.0
    cluster_keep_similarity: float = 0.9
    cluster_bridge_min_photos: int = 3
    cluster_gap_no_gps_s: float = 10.0
    cluster_embedding: str = "bioclip2-frozen"
    link_radius_m: float = 5.0
    property_buffer_m: float = 25.0
    sessions: str = "morning<11:00,noon<14:30,evening"

    coordinator_key: str | None = None
    reminder_rules_path: Path | None = None

    demo_sessions: bool = False
    demo_snapshot_path: Path | None = None
    demo_idle_hours: float = 6.0
    demo_max_sessions: int = 300
    self_url: str = "http://127.0.0.1:8000"
    commit: str | None = None

    @property
    def reminder_rules(self) -> Path:
        return self.reminder_rules_path or Path(__file__).resolve().parents[1] / "config" / "reminders.json"

    @property
    def lexington_dir(self) -> Path:
        return self.data_dir / "processed" / "lexington"

    @property
    def regional_dir(self) -> Path:
        return self.data_dir / "processed" / "regional"

    @property
    def field_photos_dir(self) -> Path:
        return self.field_photos_root or self.data_dir / "external" / "field_photos"

    @property
    def imports_dir(self) -> Path:
        return self.runtime_dir / "imports"

    @property
    def photos_dir(self) -> Path:
        return self.runtime_dir / "photos"

    @property
    def cache_dir(self) -> Path:
        return self.runtime_dir / "cache"

    @property
    def demo_dir(self) -> Path:
        return self.runtime_dir / "demo"

    @classmethod
    def from_env(cls, **overrides: object) -> Settings:
        data_dir = _env_path("UNDERSTORY_DATA_DIR", REPO_ROOT / "data")
        runtime_dir = _env_path("UNDERSTORY_API_DIR", data_dir / "api")
        values: dict[str, object] = {
            "data_dir": data_dir,
            "runtime_dir": runtime_dir,
            "database_url": os.environ.get("DATABASE_URL") or f"sqlite:///{runtime_dir / 'understory.db'}",
            "planner_url": (os.environ.get("PLANNER_URL") or "http://localhost:8090").rstrip("/"),
            "task_policy_path": _env_path(
                "UNDERSTORY_TASK_POLICY", Path(__file__).resolve().parent / "config" / "task_policy.json"
            ),
            "warm_cache": _env_bool("UNDERSTORY_WARM_CACHE", True),
            "habitat_source": os.environ.get("UNDERSTORY_HABITAT_SOURCE", "auto").strip().lower(),
            "eval_sims": _env_int("UNDERSTORY_EVAL_SIMS", 64),
            "value_sims": _env_int("UNDERSTORY_VALUE_SIMS", 64),
            "import_threads": _env_int("UNDERSTORY_IMPORT_THREADS", 4),
            "import_zoom_gate": _env_bool("UNDERSTORY_IMPORT_ZOOM_GATE", False),
            "folder_import": _env_bool("UNDERSTORY_FOLDER_IMPORT", True),
            "cluster_gap_s": _env_float("UNDERSTORY_CLUSTER_GAP_S", 45.0),
            "cluster_short_gap_s": _env_float("UNDERSTORY_CLUSTER_SHORT_GAP_S", 15.0),
            "cluster_jump_m": _env_float("UNDERSTORY_CLUSTER_JUMP_M", 6.0),
            "cluster_split_similarity": _env_float("UNDERSTORY_CLUSTER_SPLIT_SIMILARITY", 0.87),
            "cluster_keep_similarity": _env_float("UNDERSTORY_CLUSTER_KEEP_SIMILARITY", 0.9),
            "cluster_bridge_min_photos": _env_int("UNDERSTORY_CLUSTER_BRIDGE_MIN_PHOTOS", 3),
            "cluster_gap_no_gps_s": _env_float("UNDERSTORY_CLUSTER_GAP_NO_GPS_S", 10.0),
            "link_radius_m": _env_float("UNDERSTORY_LINK_RADIUS_M", 5.0),
            "property_buffer_m": _env_float("UNDERSTORY_PROPERTY_BUFFER_M", 25.0),
            "sessions": os.environ.get("UNDERSTORY_SESSIONS", "morning<11:00,noon<14:30,evening"),
            "demo_sessions": _env_bool("UNDERSTORY_DEMO_SESSIONS", False),
            "demo_idle_hours": _env_float("UNDERSTORY_DEMO_IDLE_HOURS", 6.0),
            "demo_max_sessions": _env_int("UNDERSTORY_DEMO_MAX_SESSIONS", 300),
            "self_url": (os.environ.get("UNDERSTORY_SELF_URL") or "http://127.0.0.1:8000").rstrip("/"),
        }
        if os.environ.get("UNDERSTORY_COMMIT"):
            values["commit"] = os.environ["UNDERSTORY_COMMIT"].strip()
        if os.environ.get("UNDERSTORY_SIM_WORKERS"):
            values["sim_workers"] = max(1, _env_int("UNDERSTORY_SIM_WORKERS", 1))
        if os.environ.get("UNDERSTORY_DEMO_SNAPSHOT"):
            values["demo_snapshot_path"] = _env_path("UNDERSTORY_DEMO_SNAPSHOT", REPO_ROOT)
        if os.environ.get("UNDERSTORY_FIELD_PHOTOS_DIR"):
            values["field_photos_root"] = _env_path("UNDERSTORY_FIELD_PHOTOS_DIR", data_dir)
        if os.environ.get("UNDERSTORY_COORDINATOR_KEY"):
            values["coordinator_key"] = os.environ["UNDERSTORY_COORDINATOR_KEY"]
        if os.environ.get("UNDERSTORY_REMINDER_RULES"):
            values["reminder_rules_path"] = _env_path("UNDERSTORY_REMINDER_RULES", REPO_ROOT)
        origins = os.environ.get("UNDERSTORY_CORS_ORIGINS")
        if origins:
            values["cors_origins"] = tuple(o.strip() for o in origins.split(",") if o.strip())
        values.update(overrides)
        if "database_url" not in overrides and "runtime_dir" in overrides and not os.environ.get("DATABASE_URL"):
            values["database_url"] = f"sqlite:///{Path(str(values['runtime_dir'])) / 'understory.db'}"
        return cls(**values)
