from __future__ import annotations

import base64
import contextvars
import hashlib
import itertools
import logging
import math
import queue
import re
import secrets
import shutil
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np
from PIL import Image
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, func, select

from ..db import CURRENT_DATABASE, PatchRow, utcnow
from ..errors import APIError, not_found
from ..settings import Settings
from . import images
from .capture import CaptureGate
from .clustering import ClusterParams, Shot, cluster_stream, distance_m, median_fix, spread_m
from .decision import DECISION_RULE_VERSION, ClassRegistry, DecisionRule, suggest
from .exif import LOCAL_TZ, read_meta
from .linking import LinkNode, suggest_links
from .models import FieldGroupRow, FieldImportPhotoRow, FieldImportRow, FieldPlantRow
from .places import PropertyAssigner
from .sessions import Sessions
from .vision import Vision, VisionUnavailable

log = logging.getLogger(__name__)

CONDITION_TAGS = ("overcast", "sun", "shade", "golden_hour", "close", "mid", "far")
CLASSIFY_BATCH = 4
APPROX_LOCATION_S = 90.0
SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")
SAFE_FOLDER = re.compile(r"[^A-Za-z0-9._ '()&+-]+")


def _now_local() -> datetime:
    return datetime.now(LOCAL_TZ)


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z") if ts is not None else None


def _model_key(model: dict[str, Any]) -> tuple[Any, ...]:
    return model.get("name"), model.get("checkpoint"), model.get("temperature"), model.get("embedding")


def safe_filename(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    cleaned = SAFE_NAME.sub("_", base).strip(" .")
    return cleaned or "photo.jpg"


def upload_folder(name: str) -> str | None:
    parts = [SAFE_FOLDER.sub("_", p).strip(" .") for p in name.replace("\\", "/").split("/")[:-1]]
    parts = [p for p in parts if p and p != ".."]
    return "/".join(parts)[:200] or None


def photographer_key(photo: FieldImportPhotoRow) -> str:
    exif = photo.exif or {}
    camera = " ".join(filter(None, [exif.get("make"), exif.get("model"), exif.get("software")]))
    return f"{photo.folder or ''}|{camera}"


def photographer_label(photo: FieldImportPhotoRow) -> str:
    if photo.folder:
        return photo.folder.split("/")[-1]
    exif = photo.exif or {}
    model = exif.get("model")
    if not model:
        return "Unknown camera"
    return f"{model} · iOS {exif['software']}" if exif.get("software") else model


_GENERIC_LABELS = frozenset({"other_native", "other_invasive"})


def _species_label(group: FieldGroupRow) -> str | None:
    if group.review:
        return group.review.get("label")
    top = (group.suggestion or {}).get("top") or []
    return top[0].get("species") if top else None


def distinct_species(labels: Iterable[str | None]) -> int:
    named: set[str] = set()
    unidentified = 0
    for label in labels:
        if label and label not in _GENERIC_LABELS:
            named.add(label)
        else:
            unidentified += 1
    return len(named) + unidentified

class _ContextPool(ThreadPoolExecutor):
    def submit(self, fn: Any, /, *args: Any, **kwargs: Any) -> Any:
        return super().submit(contextvars.copy_context().run, fn, *args, **kwargs)


def _decode_embedding(text: str | None) -> np.ndarray | None:
    if not text:
        return None
    vector = np.frombuffer(base64.b64decode(text), dtype=np.float16).astype(np.float32)
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 0 else None


class ImportService:
    def __init__(self, settings: Settings, engine: Engine, vision: Vision, places: PropertyAssigner,
                 registry: ClassRegistry | None = None):
        self.settings, self.engine, self.vision, self.places = settings, engine, vision, places
        self.registry = registry or ClassRegistry.load()
        self.capture_gate = CaptureGate.load()
        self.sessions = Sessions.parse(settings.sessions)
        self.params = ClusterParams(
            max_gap_s=settings.cluster_gap_s, short_gap_s=settings.cluster_short_gap_s,
            max_jump_m=settings.cluster_jump_m, split_similarity=settings.cluster_split_similarity,
            keep_similarity=settings.cluster_keep_similarity, bridge_min_photos=settings.cluster_bridge_min_photos,
            max_gap_no_gps_s=settings.cluster_gap_no_gps_s)
        self.root = settings.imports_dir
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._pool = _ContextPool(max_workers=max(1, settings.import_threads), thread_name_prefix="import")
        self._queue: queue.PriorityQueue[tuple[float, int, str | None, Path | None]] = queue.PriorityQueue()
        self._order = itertools.count()
        self._queued: set[tuple[Path | None, str]] = set()
        self._vision_error: str | None = None
        self._seconds_per_photo: float | None = None
        self._links: dict[tuple[Path | None, str], Any] = {}
        self._links_version = -1
        self._global_version = 0
        self._stopped = threading.Event()
        self._classifier = threading.Thread(target=self._classify_loop, name="import-classify", daemon=True)

    def start(self) -> None:
        with Session(self.engine) as session:
            pending = session.exec(select(FieldImportPhotoRow.id).where(FieldImportPhotoRow.status == "pending")).all()
            unclassified = [(p.id, p.taken_ts) for p in session.exec(select(FieldImportPhotoRow).where(
                FieldImportPhotoRow.status == "ready")).all() if not p.probs]
            for row in session.exec(select(FieldImportRow).where(col(FieldImportRow.upload_complete).is_(False),
                                                                  FieldImportRow.source == "folder")).all():
                row.upload_complete = True
                session.add(row)
            session.commit()
            ungrouped = session.exec(select(FieldImportRow.id).where(col(FieldImportRow.grouped_at).is_(None))).all()
        for photo_id in pending:
            self._pool.submit(self._decode, photo_id)
        for photo_id, taken_ts in unclassified:
            self._enqueue(photo_id, taken_ts)
        for import_id in ungrouped:
            self._pool.submit(self._group_settled, import_id)
        if self.capture_gate is not None:
            self._pool.submit(self._backfill_capture)
        self._classifier.start()
        if pending or unclassified:
            log.info("Resuming imports: %d photos to decode, %d to classify", len(pending), len(unclassified))

    def close(self) -> None:
        self._stopped.set()
        self._queue.put((-math.inf, -1, None, None))
        self._pool.shutdown(wait=False, cancel_futures=True)
        self.vision.close()

    def import_dir(self, import_id: str) -> Path:
        return self.root / import_id

    def thumb_path(self, photo: FieldImportPhotoRow) -> Path:
        return self.import_dir(photo.import_id) / "thumbs" / f"{photo.id}.jpg"

    def model_path(self, photo: FieldImportPhotoRow) -> Path:
        return self.import_dir(photo.import_id) / "model" / f"{photo.id}.jpg"

    def display_path(self, photo: FieldImportPhotoRow) -> Path:
        return self.import_dir(photo.import_id) / "display" / f"{photo.id}.jpg"

    def create(self, name: str | None, source: str, folder: Path | None = None) -> FieldImportRow:
        now = _now_local()
        row = FieldImportRow(
            id=f"imp-{now:%Y%m%d}-{secrets.token_hex(3)}",
            name=(name or "").strip()[:120] or (folder.name if folder else f"Photos imported {now:%b %-d, %-I:%M %p}"),
            source=source,
            folder=str(folder) if folder else None,
            params={
                "cluster": asdict(self.params),
                "sessions": self.sessions.describe(),
                "link_radius_m": self.settings.link_radius_m,
                "property_buffer_m": self.settings.property_buffer_m,
            },
        )
        self.import_dir(row.id).mkdir(parents=True, exist_ok=True)
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        return row

    def _next_seq(self, session: Session, import_id: str) -> int:
        current = session.exec(select(func.max(FieldImportPhotoRow.seq)).where(
            FieldImportPhotoRow.import_id == import_id)).one()
        return (current or 0) + 1

    def _open_import(self, session: Session, import_id: str, for_photos: bool = False) -> FieldImportRow:
        row = session.get(FieldImportRow, import_id)
        if row is None:
            raise not_found("import", import_id)
        if for_photos and (row.upload_complete or row.grouped_at is not None):
            raise APIError(409, "conflict", "This import has been analysed; add more photos as a new import")
        return row

    def add_upload(self, import_id: str, filename: str, stream: BinaryIO) -> dict[str, Any]:
        name, folder = safe_filename(filename), upload_folder(filename)
        if Path(name).suffix.lower() not in images.SUFFIXES:
            return {"filename": name, "status": "skipped", "error": "not a JPEG, PNG, or HEIC photo"}
        with self.lock, Session(self.engine) as session:
            self._open_import(session, import_id, for_photos=True)
            seq = self._next_seq(session, import_id)
            photo_id = f"{import_id}-p{seq:04d}"
            session.add(FieldImportPhotoRow(id=photo_id, import_id=import_id, seq=seq, filename=name, folder=folder,
                                            source_path="", sha256="", bytes=0))
            session.commit()
        target = self.import_dir(import_id) / "originals" / f"{seq:04d}-{name}"
        target.parent.mkdir(parents=True, exist_ok=True)
        digest, size = hashlib.sha256(), 0
        with target.open("wb") as out:
            while chunk := stream.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
                size += len(chunk)
        with self.lock, Session(self.engine) as session:
            photo = session.get(FieldImportPhotoRow, photo_id)
            assert photo is not None
            photo.source_path, photo.sha256, photo.bytes = str(target), digest.hexdigest(), size
            self._mark_duplicate(session, photo)
            session.add(photo)
            self._touch(session, import_id)
            session.commit()
            result = {"id": photo.id, "filename": name, "status": photo.status, "duplicate_of": photo.duplicate_of}
        if result["status"] == "pending":
            self._pool.submit(self._decode, photo_id)
        return result

    def add_folder(self, import_id: str, folder: Path, recursive: bool) -> int:
        files = sorted(p for p in (folder.rglob("*") if recursive else folder.iterdir())
                       if p.is_file() and images.is_photo(p))
        ids = []
        with self.lock, Session(self.engine) as session:
            self._open_import(session, import_id, for_photos=True)
            seq = self._next_seq(session, import_id)
            for path in files:
                photo_id = f"{import_id}-p{seq:04d}"
                sub = path.parent.relative_to(folder).as_posix()
                session.add(FieldImportPhotoRow(id=photo_id, import_id=import_id, seq=seq, filename=path.name,
                                                folder=None if sub == "." else sub, source_path=str(path.resolve()),
                                                sha256="", bytes=path.stat().st_size))
                ids.append(photo_id)
                seq += 1
            row = session.get(FieldImportRow, import_id)
            assert row is not None
            row.upload_complete = True
            self._touch(session, import_id)
            session.commit()
        for photo_id in ids:
            self._pool.submit(self._decode, photo_id)
        if not ids:
            self._pool.submit(self._group_settled, import_id)
        return len(ids)

    def finish_upload(self, import_id: str) -> None:
        with self.lock, Session(self.engine) as session:
            row = self._open_import(session, import_id)
            row.upload_complete = True
            self._touch(session, import_id)
            session.commit()
        self._pool.submit(self._group_settled, import_id)

    def _mark_duplicate(self, session: Session, photo: FieldImportPhotoRow) -> None:
        twin = session.exec(select(FieldImportPhotoRow).where(
            FieldImportPhotoRow.sha256 == photo.sha256, FieldImportPhotoRow.id != photo.id,
            col(FieldImportPhotoRow.status).in_(["pending", "ready"])).order_by(col(FieldImportPhotoRow.id))).first()
        if twin is not None and (twin.import_id != photo.import_id or twin.seq < photo.seq):
            photo.status, photo.duplicate_of = "duplicate", twin.id

    SAME_SHOT_S = 0.002

    def _same_shot(self, session: Session, photo: FieldImportPhotoRow) -> str | None:
        if photo.taken_ts is None:
            return None
        model = (photo.exif or {}).get("model")
        near = session.exec(select(FieldImportPhotoRow).where(
            FieldImportPhotoRow.id != photo.id, col(FieldImportPhotoRow.status).in_(["ready"]),
            col(FieldImportPhotoRow.taken_ts).between(photo.taken_ts - self.SAME_SHOT_S,
                                                      photo.taken_ts + self.SAME_SHOT_S))).all()
        for twin in sorted(near, key=lambda p: (p.import_id, p.seq)):
            same_camera = model is None or (twin.exif or {}).get("model") in (None, model)
            if same_camera and (twin.import_id != photo.import_id or twin.seq < photo.seq):
                return twin.id
        for row in session.exec(select(PatchRow)).all():
            for shot in (row.document or {}).get("photos") or []:
                when = shot.get("taken_at")
                try:
                    taken = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
                except ValueError:
                    continue
                if taken.tzinfo is not None and abs(taken.timestamp() - photo.taken_ts) <= self.SAME_SHOT_S:
                    return f"patch:{row.id}"
        return None

    def _decode(self, photo_id: str) -> None:
        try:
            self._decode_photo(photo_id)
        except Exception:
            log.exception("Decoding %s failed", photo_id)
            with self.lock, Session(self.engine) as session:
                photo = session.get(FieldImportPhotoRow, photo_id)
                if photo is not None and photo.status == "pending":
                    photo.status, photo.error = "failed", "could not be processed"
                    session.add(photo)
                    self._touch(session, photo.import_id)
                    session.commit()
        with Session(self.engine) as session:
            photo = session.get(FieldImportPhotoRow, photo_id)
            import_id = photo.import_id if photo else None
        if import_id:
            self._group_settled(import_id)

    def _decode_photo(self, photo_id: str) -> None:
        with Session(self.engine) as session:
            photo = session.get(FieldImportPhotoRow, photo_id)
            if photo is None or photo.status != "pending":
                return
            source = Path(photo.source_path)
            if not photo.sha256:
                digest = hashlib.sha256()
                with source.open("rb") as f:
                    while chunk := f.read(1 << 20):
                        digest.update(chunk)
                with self.lock:
                    photo.sha256 = digest.hexdigest()
                    self._mark_duplicate(session, photo)
                    session.add(photo)
                    session.commit()
                    if photo.status == "duplicate":
                        self._touch(session, photo.import_id)
                        session.commit()
                        return
            thumb, model = self.thumb_path(photo), self.model_path(photo)
        try:
            decoded = images.decode(source, thumb, model)
        except images.UnreadablePhoto as error:
            with self.lock, Session(self.engine) as session:
                photo = session.get(FieldImportPhotoRow, photo_id)
                assert photo is not None
                photo.status, photo.error = "failed", str(error)
                session.add(photo)
                self._touch(session, photo.import_id)
                session.commit()
            return
        meta = decoded.meta
        with self.lock, Session(self.engine) as session:
            photo = session.get(FieldImportPhotoRow, photo_id)
            assert photo is not None
            photo.format, photo.width, photo.height = decoded.format, meta.width, meta.height
            if meta.taken_at is not None:
                photo.taken_ts = meta.taken_at.timestamp()
                photo.taken_local = meta.taken_at.isoformat(timespec="milliseconds")
                photo.time_source = "exif_assumed_tz" if meta.tz_assumed else "exif"
                photo.session = self.sessions.of(meta.taken_at)
            else:
                photo.time_source = "none"
            photo.lat, photo.lon, photo.altitude_m = meta.lat, meta.lon, meta.altitude_m
            photo.gps_accuracy_m, photo.heading_deg = meta.gps_accuracy_m, meta.heading_deg
            ev100 = meta.ev100
            photo.exif = {
                "make": meta.make, "model": meta.model, "software": meta.software,
                "exposure_time_s": meta.exposure_time_s,
                "f_number": meta.f_number, "iso": meta.iso, "brightness_ev": meta.brightness_ev,
                "ev100": round(ev100, 2) if ev100 is not None else None,
                **self._capture(meta.make, meta.model, meta.focal35_mm, meta.digital_zoom_ratio, decoded.sharpness),
            }
            photo.photographer = photographer_key(photo)
            twin = self._same_shot(session, photo)
            photo.status, photo.duplicate_of = ("duplicate", twin) if twin else ("ready", None)
            taken_ts = photo.taken_ts
            session.add(photo)
            self._touch(session, photo.import_id)
            session.commit()
        if not twin:
            self._enqueue(photo_id, taken_ts)

    def _vision_down(self) -> bool:
        return self.vision.describe()["state"] in ("off", "failed") or self._vision_error is not None

    def _group_settled(self, import_id: str) -> None:
        with self.lock, Session(self.engine) as session:
            row = session.get(FieldImportRow, import_id)
            if row is None or not row.upload_complete:
                return
            photos = session.exec(select(FieldImportPhotoRow).where(FieldImportPhotoRow.import_id == import_id)).all()
            if any(p.status == "pending" for p in photos):
                return
            ready = [p for p in photos if p.status == "ready"]
            down = self._vision_down()
            embedding = ((row.model or self._model_info() or {}).get("embedding"))
            use_looks = embedding == self.settings.cluster_embedding
            streams: dict[str, list[FieldImportPhotoRow]] = defaultdict(list)
            untimed = []
            for photo in ready:
                if photo.group_id is None:
                    (untimed if photo.taken_ts is None else streams[photo.photographer or ""]).append(photo)
            clusters: list[list[FieldImportPhotoRow]] = []
            for members in streams.values():
                members.sort(key=lambda p: (p.taken_ts, p.filename, p.seq))
                settled = list(itertools.takewhile(lambda p: p.probs is not None or down, members))
                if not settled:
                    continue
                by_id = {p.id: p for p in settled}
                shots = [Shot(p.id, p.taken_ts, p.lat, p.lon, p.filename, p.photographer or "",
                              _decode_embedding(p.embedding) if use_looks else None) for p in settled]
                found = cluster_stream(shots, self.params)
                if len(settled) < len(members):
                    found = found[:-1]
                clusters += [[by_id[s.key] for s in group] for group in found]
            clusters += [[p] for p in sorted(untimed, key=lambda p: (p.filename, p.seq)) if p.probs is not None or down]
            if not clusters and row.grouped_at is not None:
                return
            ordinal = session.exec(select(func.max(FieldGroupRow.ordinal)).where(
                FieldGroupRow.import_id == import_id)).one() or 0
            clusters.sort(key=lambda c: (c[0].taken_ts is None, c[0].taken_ts or 0, c[0].filename))
            for members in clusters:
                ordinal += 1
                plant = self._new_plant(session)
                group = FieldGroupRow(id=f"{import_id}-g{ordinal:03d}", import_id=import_id, ordinal=ordinal,
                                      photo_ids=[p.id for p in members], own_plant_id=plant.id, plant_id=plant.id,
                                      tags=[])
                for photo in members:
                    photo.group_id = group.id
                    session.add(photo)
                self._describe_group(group, members, ready, row.model)
                session.add(group)
            grouped = sum(1 for p in ready if p.group_id is not None)
            if grouped == len(ready) and row.grouped_at is None:
                row.grouped_at = utcnow()
                log.info("Import %s: %d photos grouped into %d plants", import_id, len(ready), ordinal)
            if clusters or row.grouped_at is not None:
                self._touch(session, import_id)
            session.commit()

    def _new_plant(self, session: Session) -> FieldPlantRow:
        number = (session.exec(select(func.max(FieldPlantRow.number))).one() or 0) + 1
        plant = FieldPlantRow(id=f"P{number:04d}", number=number)
        session.add(plant)
        session.flush()
        return plant

    def _describe_group(self, group: FieldGroupRow, members: list[FieldImportPhotoRow],
                        neighbours: Iterable[FieldImportPhotoRow], model: dict[str, Any] | None) -> None:
        members = sorted(members, key=lambda p: (p.taken_ts is None, p.taken_ts or 0, p.seq))
        group.photo_ids = [p.id for p in members]
        times = [p.taken_ts for p in members if p.taken_ts is not None]
        group.start_ts, group.end_ts = (min(times), max(times)) if times else (None, None)
        group.start_local = next((p.taken_local for p in members if p.taken_ts is not None), None)
        sessions = Counter(p.session for p in members if p.session)
        group.session = sessions.most_common(1)[0][0] if sessions else None
        group.photographer = photographer_label(members[0]) if members else None
        fixes = [(p.lat, p.lon) for p in members if p.lat is not None and p.lon is not None]
        group.location_source, group.gps_spread_m, group.n_gps = None, None, len(fixes)
        if fixes:
            group.lat, group.lon = median_fix(fixes)
            group.location_source, group.gps_spread_m = "gps", round(spread_m(fixes), 1)
        else:
            group.lat = group.lon = None
            if group.start_ts is not None:
                stream = members[0].photographer
                near = [p for p in neighbours if p.lat is not None and p.taken_ts is not None
                        and p.photographer == stream and abs(p.taken_ts - group.start_ts) <= APPROX_LOCATION_S]
                if near:
                    best = min(near, key=lambda p: abs(p.taken_ts - group.start_ts))
                    group.lat, group.lon, group.location_source = best.lat, best.lon, "nearby_photo"
        if group.property_source == "steward":
            pass
        elif group.lat is not None and group.lon is not None:
            placed = self.places.place(group.lon, group.lat)
            group.property_id, group.property_distance_m = placed.property_id, placed.distance_m
            group.property_source = "gps"
        else:
            group.property_id = group.property_distance_m = group.property_source = None
        group.suggestion = self._suggestion(members, model)

    def _rule(self, model: dict[str, Any] | None) -> DecisionRule | None:
        deploy = (model or {}).get("deploy")
        return DecisionRule.from_deploy(deploy, self.registry) if deploy else None

    def _suggestion(self, members: list[FieldImportPhotoRow], model: dict[str, Any] | None) -> dict | None:
        classified = [p for p in members if p.probs]
        if not classified:
            return None
        gate = None
        if self.capture_gate is not None:
            gate = [str((p.exif or {}).get("gate") or "") for p in classified]
        result = suggest(np.array([p.probs for p in classified], dtype=np.float64), self.registry, self._rule(model),
                         gate, self.capture_gate.retake_hint if self.capture_gate else None)
        result["n_classified"] = len(classified)
        result["model"] = (model or {}).get("name")
        return result

    def _model_info(self) -> dict[str, Any] | None:
        return self.vision.describe().get("model")

    def _enqueue(self, photo_id: str, taken_ts: float | None) -> None:
        database = CURRENT_DATABASE.get()
        with self.lock:
            if (database, photo_id) in self._queued:
                return
            self._queued.add((database, photo_id))
        self._queue.put((taken_ts if taken_ts is not None else math.inf, next(self._order), photo_id, database))

    def retry_classification(self, import_id: str) -> int:
        self._vision_error = None
        with Session(self.engine) as session:
            rows = [(p.id, p.taken_ts) for p in session.exec(select(FieldImportPhotoRow).where(
                FieldImportPhotoRow.import_id == import_id, FieldImportPhotoRow.status == "ready")).all()
                if not p.probs]
        for photo_id, taken_ts in rows:
            self._enqueue(photo_id, taken_ts)
        return len(rows)

    def _classify_loop(self) -> None:
        while not self._stopped.is_set():
            try:
                first = self._queue.get(timeout=5)
            except queue.Empty:
                self.vision.idle()
                continue
            if first[2] is None:
                return
            batch = [first]
            while len(batch) < CLASSIFY_BATCH:
                try:
                    item = self._queue.get_nowait()
                except queue.Empty:
                    break
                if item[2] is None:
                    return
                batch.append(item)
            by_database: dict[Path | None, list[str]] = defaultdict(list)
            for _, _, photo_id, database in batch:
                by_database[database].append(photo_id)
            for database, photo_ids in by_database.items():
                token = CURRENT_DATABASE.set(database)
                try:
                    self._classify(photo_ids)
                except Exception:
                    log.exception("Classification batch failed")
                finally:
                    CURRENT_DATABASE.reset(token)
                    with self.lock:
                        self._queued.difference_update((database, photo_id) for photo_id in photo_ids)

    def _classify(self, photo_ids: list[str]) -> None:
        with Session(self.engine) as session:
            photos = [p for p in (session.get(FieldImportPhotoRow, i) for i in photo_ids)
                      if p is not None and p.status == "ready" and not p.probs]
            paths = [self.model_path(p) for p in photos]
        if not photos:
            return
        started = time.monotonic()
        try:
            predictions = self.vision.classify(paths)
        except VisionUnavailable as error:
            self._vision_error = str(error)
            with self.lock, Session(self.engine) as session:
                for import_id in {p.import_id for p in photos}:
                    self._touch(session, import_id)
                session.commit()
            for import_id in {p.import_id for p in photos}:
                self._group_settled(import_id)
            return
        self._vision_error = None
        per_photo = (time.monotonic() - started) / len(photos)
        self._seconds_per_photo = per_photo if self._seconds_per_photo is None else (
            0.7 * self._seconds_per_photo + 0.3 * per_photo)
        model = self._model_info()
        self._check_rule_version(model)
        with self.lock, Session(self.engine) as session:
            for import_id in {p.import_id for p in photos}:
                imp = session.get(FieldImportRow, import_id)
                if imp is not None and imp.model and model and _model_key(imp.model) != _model_key(model):
                    self._restart_with_model(session, imp)
            touched: dict[str, set[str]] = {}
            for photo, prediction in zip(photos, predictions, strict=True):
                row = session.get(FieldImportPhotoRow, photo.id)
                if row is None:
                    continue
                if prediction.probs is None:
                    row.status, row.error = "failed", prediction.error or "the classifier could not read it"
                else:
                    row.probs, row.model_action, row.classified_at = prediction.probs, prediction.action, utcnow()
                    row.embedding = prediction.embedding
                session.add(row)
                touched.setdefault(row.import_id, set())
                if row.group_id:
                    touched[row.import_id].add(row.group_id)
            for import_id, group_ids in touched.items():
                imp = session.get(FieldImportRow, import_id)
                if imp is not None and model and imp.model != model:
                    imp.model = model
                    session.add(imp)
                for group_id in group_ids:
                    self._refresh_suggestion(session, group_id, model)
                self._touch(session, import_id)
            session.commit()
        for import_id in touched:
            self._group_settled(import_id)

    def _restart_with_model(self, session: Session, imp: FieldImportRow) -> None:
        log.info("Import %s: the classifier changed to %s; reclassifying its photos", imp.id,
                 (self._model_info() or {}).get("name"))
        for photo in session.exec(select(FieldImportPhotoRow).where(FieldImportPhotoRow.import_id == imp.id)):
            if not photo.probs:
                continue
            photo.probs, photo.model_action, photo.classified_at, photo.embedding = None, None, None, None
            session.add(photo)
            self._queue.put((photo.taken_ts if photo.taken_ts is not None else math.inf, next(self._order), photo.id))
        imp.model = None
        session.add(imp)

    def _check_rule_version(self, model: dict[str, Any] | None) -> None:
        version = (model or {}).get("decision_rule_version")
        if version is not None and version != DECISION_RULE_VERSION:
            log.warning("The vision pipeline's decision rule is v%s but the API implements v%s; update "
                        "fieldimport/decision.py", version, DECISION_RULE_VERSION)

    def _refresh_suggestion(self, session: Session, group_id: str, model: dict[str, Any] | None = None) -> None:
        group = session.get(FieldGroupRow, group_id)
        if group is None:
            return
        members = [session.get(FieldImportPhotoRow, i) for i in group.photo_ids]
        group.suggestion = self._suggestion([m for m in members if m is not None], model)
        session.add(group)

    def _capture(self, make: str | None, model: str | None, focal35: float | None, digital_zoom: float | None,
                 sharpness: float | None) -> dict[str, Any]:
        fields: dict[str, Any] = {"focal35_mm": focal35, "digital_zoom_ratio": digital_zoom,
                                  "sharpness": round(sharpness, 7) if sharpness is not None else None}
        if self.capture_gate is not None:
            zoom, source = self.capture_gate.zoom(make, model, focal35, digital_zoom)
            fields.update(zoom=round(zoom, 3) if zoom is not None else None, zoom_source=source,
                          gate=self._gate(zoom, sharpness), gate_rule=self._gate_rule)
        return fields

    @property
    def _gate_rule(self) -> str:
        return "zoom+sharpness" if self.settings.import_zoom_gate else "sharpness"

    def _gate(self, zoom: float | None, sharpness: float | None) -> str:
        assert self.capture_gate is not None
        return self.capture_gate.check(zoom if self.settings.import_zoom_gate else None, sharpness)

    def _rejudge_capture(self, photo_ids: list[str]) -> None:
        with self.lock, Session(self.engine) as session:
            groups: dict[str, set[str]] = defaultdict(set)
            for photo_id in photo_ids:
                row = session.get(FieldImportPhotoRow, photo_id)
                if row is None:
                    continue
                exif = dict(row.exif or {})
                exif.update(gate=self._gate(exif.get("zoom"), exif.get("sharpness")), gate_rule=self._gate_rule)
                row.exif = exif
                session.add(row)
                if row.group_id:
                    groups[row.import_id].add(row.group_id)
            for import_id, group_ids in groups.items():
                imp = session.get(FieldImportRow, import_id)
                for group_id in group_ids:
                    self._refresh_suggestion(session, group_id, imp.model if imp else None)
                self._touch(session, import_id)
            session.commit()
        log.info("Capture gate: judged %d photos again under the %s rule", len(photo_ids), self._gate_rule)

    def _backfill_capture(self) -> None:
        with Session(self.engine) as session:
            ready = session.exec(select(FieldImportPhotoRow).where(FieldImportPhotoRow.status == "ready")).all()
            todo = [(p.id, p.source_path) for p in ready if "gate" not in (p.exif or {})]
            rejudge = [p.id for p in ready
                       if "gate" in (p.exif or {}) and (p.exif or {}).get("gate_rule") != self._gate_rule]
        if rejudge:
            self._rejudge_capture(rejudge)
        if not todo:
            return
        log.info("Capture gate: measuring %d photos decoded before it existed", len(todo))
        measured: dict[str, dict[str, Any]] = {}
        for photo_id, source in todo:
            if self._stopped.is_set():
                return
            try:
                with Image.open(source) as image:
                    meta = read_meta(image)
                sharp = images.measure_sharpness(Path(source))
            except Exception:
                log.warning("Capture gate: could not measure %s", source)
                continue
            measured[photo_id] = self._capture(meta.make, meta.model, meta.focal35_mm, meta.digital_zoom_ratio, sharp)
        with self.lock, Session(self.engine) as session:
            groups: dict[str, set[str]] = defaultdict(set)
            for photo_id, fields in measured.items():
                row = session.get(FieldImportPhotoRow, photo_id)
                if row is None:
                    continue
                row.exif = {**(row.exif or {}), **fields}
                session.add(row)
                if row.group_id:
                    groups[row.import_id].add(row.group_id)
            for import_id, group_ids in groups.items():
                imp = session.get(FieldImportRow, import_id)
                for group_id in group_ids:
                    self._refresh_suggestion(session, group_id, imp.model if imp else None)
                self._touch(session, import_id)
            session.commit()
        log.info("Capture gate: measured %d photos", len(measured))

    def _group_for_edit(self, session: Session, import_id: str, group_id: str) -> FieldGroupRow:
        group = session.get(FieldGroupRow, group_id)
        if group is None or group.import_id != import_id:
            raise not_found("plant group", group_id)
        return group

    def review(self, import_id: str, group_id: str, *, label: str | None, unsure: bool, clear: bool,
               notes: str | None, blind: bool = False) -> list[str]:
        with self.lock, Session(self.engine) as session:
            group = self._group_for_edit(session, import_id, group_id)
            suggested = group.suggestion["top"][0]["species"] if group.suggestion else None
            now = utcnow().isoformat().replace("+00:00", "Z")
            if clear:
                group.review = None
            elif unsure:
                group.review = {"status": "unsure", "label": None, "label_source": "unsure",
                                "suggested": suggested, "reviewed_at": now}
            elif label is not None:
                if not self.registry.is_label(label):
                    raise APIError(422, "invalid_request", f"unknown species {label!r}")
                if suggested is None:
                    status, source = "labeled", "steward_labeled"
                elif label == suggested:
                    status, source = "confirmed", "steward_confirmed"
                else:
                    status, source = "corrected", "steward_corrected"
                if blind:
                    source = "blind"
                group.review = {"status": status, "label": label, "label_source": source, "suggested": suggested,
                                "suggested_p": group.suggestion["top"][0]["p"] if group.suggestion else None,
                                "reviewed_at": now}
            if notes is not None:
                group.notes = notes.strip()[:2000]
            session.add(group)
            self._touch(session, import_id)
            session.commit()
        return [group_id]

    def set_condition(self, import_id: str, group_id: str, session_name: str | None,
                      tags: list[str] | None) -> list[str]:
        if session_name is not None and session_name not in self.sessions.names:
            raise APIError(422, "invalid_request", f"session must be one of {', '.join(self.sessions.names)}")
        if tags is not None and any(t not in CONDITION_TAGS for t in tags):
            raise APIError(422, "invalid_request", f"tags must be among {', '.join(CONDITION_TAGS)}")
        with self.lock, Session(self.engine) as session:
            group = self._group_for_edit(session, import_id, group_id)
            if session_name is not None:
                group.session = session_name
            if tags is not None:
                group.tags = sorted(set(tags), key=CONDITION_TAGS.index)
            session.add(group)
            self._touch(session, import_id)
            session.commit()
        return [group_id]

    def set_property(self, import_id: str, group_id: str, property_id: str | None) -> list[str]:
        if property_id is not None and property_id not in self.places.names:
            raise APIError(422, "invalid_request", f"unknown property {property_id!r}")
        with self.lock, Session(self.engine) as session:
            group = self._group_for_edit(session, import_id, group_id)
            group.property_id, group.property_distance_m = property_id, None
            group.property_source = "steward" if property_id is not None else None
            session.add(group)
            self._touch(session, import_id)
            session.commit()
        return [group_id]

    def _members(self, session: Session, group: FieldGroupRow) -> list[FieldImportPhotoRow]:
        return [p for p in (session.get(FieldImportPhotoRow, i) for i in group.photo_ids) if p is not None]

    def split(self, import_id: str, group_id: str, photo_ids: list[str]) -> tuple[list[str], list[str]]:
        with self.lock, Session(self.engine) as session:
            group = self._group_for_edit(session, import_id, group_id)
            moving = set(photo_ids)
            if not moving or not moving < set(group.photo_ids):
                raise APIError(422, "invalid_request", "choose some, but not all, of the group's photos to split off")
            neighbours = session.exec(select(FieldImportPhotoRow).where(
                FieldImportPhotoRow.import_id == import_id, FieldImportPhotoRow.status == "ready")).all()
            members = self._members(session, group)
            ordinal = (session.exec(select(func.max(FieldGroupRow.ordinal)).where(
                FieldGroupRow.import_id == import_id)).one() or 0) + 1
            plant = self._new_plant(session)
            new = FieldGroupRow(id=f"{import_id}-g{ordinal:03d}", import_id=import_id, ordinal=ordinal,
                                photo_ids=[], own_plant_id=plant.id, plant_id=plant.id, tags=list(group.tags))
            stay = [p for p in members if p.id not in moving]
            go = [p for p in members if p.id in moving]
            for photo in go:
                photo.group_id = new.id
                session.add(photo)
            model = self._open_import(session, import_id).model
            self._describe_group(group, stay, neighbours, model)
            self._describe_group(new, go, neighbours, model)
            group.review = None
            session.add(group)
            session.add(new)
            self._touch(session, import_id)
            session.commit()
            return [group.id, new.id], []

    def merge(self, import_id: str, group_id: str, with_group_id: str | None) -> tuple[list[str], list[str]]:
        with self.lock, Session(self.engine) as session:
            group = self._group_for_edit(session, import_id, group_id)
            if with_group_id is None:
                others = session.exec(select(FieldGroupRow).where(FieldGroupRow.import_id == import_id,
                                                                  FieldGroupRow.id != group_id)).all()
                earlier = [g for g in others if self._order_key(g) < self._order_key(group)]
                if not earlier:
                    raise APIError(409, "conflict", "This is the first plant of the import; nothing to merge with")
                other = max(earlier, key=self._order_key)
            else:
                other = self._group_for_edit(session, import_id, with_group_id)
                if other.id == group.id:
                    raise APIError(422, "invalid_request", "a group cannot merge with itself")
            keep, absorb = sorted([group, other], key=self._order_key)
            neighbours = session.exec(select(FieldImportPhotoRow).where(
                FieldImportPhotoRow.import_id == import_id, FieldImportPhotoRow.status == "ready")).all()
            members = self._members(session, keep) + self._members(session, absorb)
            for photo in members:
                photo.group_id = keep.id
                session.add(photo)
            self._describe_group(keep, members, neighbours, self._open_import(session, import_id).model)
            keep.review = None
            keep.tags = sorted(set(keep.tags) | set(absorb.tags), key=CONDITION_TAGS.index)
            keep.notes = "\n".join(n for n in (keep.notes, absorb.notes) if n)
            for linked in session.exec(select(FieldGroupRow).where(
                    FieldGroupRow.plant_id == absorb.own_plant_id, FieldGroupRow.id != absorb.id)).all():
                linked.plant_id = keep.plant_id
                session.add(linked)
            session.delete(absorb)
            session.add(keep)
            self._touch(session, import_id)
            session.commit()
            return [keep.id], [absorb.id]

    @staticmethod
    def _order_key(group: FieldGroupRow) -> tuple[float, int]:
        return (group.start_ts if group.start_ts is not None else float("inf"), group.ordinal)

    def link(self, import_id: str, group_id: str, plant_id: str | None, source: str) -> list[str]:
        with self.lock, Session(self.engine) as session:
            group = self._group_for_edit(session, import_id, group_id)
            changed = [group_id]
            if plant_id is None or plant_id == group.own_plant_id:
                group.plant_id, group.link_source = group.own_plant_id, None
            else:
                if session.get(FieldPlantRow, plant_id) is None or not session.exec(
                        select(FieldGroupRow.id).where(FieldGroupRow.plant_id == plant_id)).first():
                    raise not_found("plant", plant_id)
                group.plant_id, group.link_source = plant_id, source
                for other in session.exec(select(FieldGroupRow).where(
                        FieldGroupRow.plant_id == group.own_plant_id, FieldGroupRow.id != group.id)).all():
                    other.plant_id = plant_id
                    session.add(other)
                    changed.append(other.id)
            session.add(group)
            self._touch(session, import_id)
            session.commit()
        return changed

    def plant_candidates(self, import_id: str, group_id: str, query: str, limit: int = 24) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            group = self._group_for_edit(session, import_id, group_id)
            groups = session.exec(select(FieldGroupRow).where(FieldGroupRow.id != group_id)).all()
            plants = {p.id: p for p in session.exec(select(FieldPlantRow)).all()}
            imports = {i.id: i for i in session.exec(select(FieldImportRow)).all()}
            thumbs = self._first_photos(session, groups)
        q = query.strip().lower().lstrip("#")
        rows: dict[str, dict[str, Any]] = {}
        for g in groups:
            if g.plant_id == group.plant_id:
                continue
            species = self._species(g)
            plant = plants.get(g.plant_id)
            if plant is None:
                continue
            distance = (distance_m(group.lat, group.lon, g.lat, g.lon)
                        if None not in (group.lat, group.lon, g.lat, g.lon) else None)
            haystack = " ".join(filter(None, [str(plant.number), plant.id.lower(), species or "",
                                              (species or "").replace("_", " "),
                                              self.places.names.get(g.property_id or "", "").lower(), g.session]))
            if q.isdigit() and plant.number != int(q):
                continue
            if q and not q.isdigit() and q not in haystack:
                continue
            entry = rows.setdefault(plant.id, {"plant_id": plant.id, "number": plant.number, "species": species,
                                               "distance_m": None, "visits": []})
            entry["visits"].append({"group_id": g.id, "session": g.session, "start": _iso(g.start_ts),
                                    "start_local": g.start_local,
                                    "import_name": imports[g.import_id].name if g.import_id in imports else None,
                                    "thumb": thumbs.get(g.id)})
            if distance is not None and (entry["distance_m"] is None or distance < entry["distance_m"]):
                entry["distance_m"] = round(distance, 1)
            entry["species"] = entry["species"] or species
        ranked = sorted(rows.values(), key=lambda r: (r["distance_m"] is None, r["distance_m"] or 0, -r["number"]))
        return ranked[:limit]

    def _first_photos(self, session: Session, groups: Iterable[FieldGroupRow]) -> dict[str, str]:
        return {g.id: f"imports/{g.import_id}/photos/{g.photo_ids[0]}/thumb.jpg" for g in groups if g.photo_ids}

    def _species(self, group: FieldGroupRow) -> str | None:
        if group.review and group.review.get("label"):
            return group.review["label"]
        if group.suggestion:
            return group.suggestion["top"][0]["species"]
        return None

    def _touch(self, session: Session, import_id: str) -> None:
        row = session.get(FieldImportRow, import_id)
        if row is not None:
            row.version += 1
            row.updated_at = utcnow()
            session.add(row)
        self._global_version += 1

    def list_imports(self) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            rows = session.exec(select(FieldImportRow).order_by(col(FieldImportRow.created_at).desc())).all()
            counts = dict(session.exec(select(FieldImportPhotoRow.import_id, func.count()).group_by(
                FieldImportPhotoRow.import_id)).all())
            groups = dict(session.exec(select(FieldGroupRow.import_id, func.count()).group_by(
                FieldGroupRow.import_id)).all())
            labels: dict[str, dict[str, str | None]] = {}
            days: dict[str, set[str]] = {}
            for group in session.exec(select(FieldGroupRow)).all():
                labels.setdefault(group.import_id, {}).setdefault(group.plant_id, _species_label(group))
                if group.start_local:
                    days.setdefault(group.import_id, set()).add(group.start_local[:10])
        return [{"id": r.id, "name": r.name, "source": r.source, "created_at": r.created_at.isoformat(),
                 "photos": counts.get(r.id, 0), "plants": groups.get(r.id, 0),
                 "species": distinct_species(labels.get(r.id, {}).values()),
                 "taken_on": sorted(days.get(r.id, ())),
                 "committed_at": r.committed_at.isoformat() if r.committed_at else None, "version": r.version}
                for r in rows]

    def status(self, import_id: str) -> dict[str, Any]:
        with Session(self.engine) as session:
            row = self._open_import(session, import_id)
            photos = session.exec(select(FieldImportPhotoRow).where(FieldImportPhotoRow.import_id == import_id)).all()
            return {"id": row.id, "version": row.version, **self._progress(row, photos)}

    def _progress(self, row: FieldImportRow, photos: list[FieldImportPhotoRow]) -> dict[str, Any]:
        statuses = Counter(p.status for p in photos)
        classified = sum(1 for p in photos if p.probs)
        ready = statuses["ready"]
        grouped = sum(1 for p in photos if p.status == "ready" and p.group_id is not None)
        vision = self.vision.describe()
        unavailable = self._vision_down()
        remaining = ready - classified
        if not row.upload_complete:
            stage = "receiving"
        elif statuses["pending"]:
            stage = "decoding"
        elif remaining and not unavailable:
            stage = "classifying"
        elif grouped < ready:
            stage = "grouping"
        else:
            stage = "ready"
        eta = round(remaining * self._seconds_per_photo) if remaining and self._seconds_per_photo else None
        return {
            "stage": stage,
            "progress": {"photos": len(photos), "decoded": ready + statuses["failed"], "failed": statuses["failed"],
                         "duplicates": statuses["duplicate"], "ready": ready, "classified": classified,
                         "grouped": grouped, "eta_s": eta if stage == "classifying" else None},
            "vision": {**vision, "error": self._vision_error if unavailable else None},
        }

    def state(self, import_id: str) -> dict[str, Any]:
        with Session(self.engine) as session:
            row = self._open_import(session, import_id)
            photos = session.exec(select(FieldImportPhotoRow).where(FieldImportPhotoRow.import_id == import_id)
                                  .order_by(col(FieldImportPhotoRow.seq))).all()
            groups = session.exec(select(FieldGroupRow).where(FieldGroupRow.import_id == import_id)).all()
            all_groups = session.exec(select(FieldGroupRow)).all()
            plants = {p.id: p for p in session.exec(select(FieldPlantRow)).all()}
            imports = {i.id: i.name for i in session.exec(select(FieldImportRow)).all()}
            thumbs = self._first_photos(session, all_groups)
            groups = sorted(groups, key=self._order_key)
            links = self._link_suggestions(import_id, groups, all_groups)
            conflicts = self._conflicts(all_groups, {g.plant_id for g in groups})
            visits_of: dict[str, list[FieldGroupRow]] = {}
            for g in all_groups:
                visits_of.setdefault(g.plant_id, []).append(g)
            out_groups = [self._group_json(g, plants, imports, thumbs, links.get(g.id), visits_of, conflicts)
                          for g in groups]
            reviews = Counter((g.review or {}).get("status", "pending") for g in groups)
            return {
                "id": row.id, "name": row.name, "source": row.source, "folder": row.folder,
                "created_at": row.created_at.isoformat(), "version": row.version,
                **self._progress(row, list(photos)),
                "model": row.model or self._model_info(),
                "decision_rule_version": DECISION_RULE_VERSION,
                "params": row.params,
                "condition_tags": list(CONDITION_TAGS),
                "properties": [{"id": k, "name": v}
                               for k, v in sorted(self.places.names.items(), key=lambda kv: kv[1])],
                "photos": [self._photo_json(p) for p in photos],
                "groups": out_groups,
                "summary": {"groups": len(groups), "reviewed": len(groups) - reviews["pending"],
                            "confirmed": reviews["confirmed"], "corrected": reviews["corrected"],
                            "labeled": reviews["labeled"], "unsure": reviews["unsure"],
                            "linked": sum(1 for g in groups if g.plant_id != g.own_plant_id),
                            "conflicts": len([g for g in groups if g.plant_id in conflicts]),
                            "photographers": dict(Counter(photographer_label(p) for p in photos
                                                          if p.status == "ready"))},
                "committed_at": row.committed_at.isoformat() if row.committed_at else None,
                "commit": row.commit,
            }

    def _photo_json(self, p: FieldImportPhotoRow) -> dict[str, Any]:
        top = None
        if p.probs:
            i = int(np.argmax(p.probs))
            top = {"species": self.registry.keys[i], "p": round(float(p.probs[i]), 4)}
        return {
            "id": p.id, "filename": p.filename, "folder": p.folder, "photographer": photographer_label(p),
            "status": p.status, "error": p.error, "duplicate_of": p.duplicate_of,
            "group_id": p.group_id, "taken": p.taken_local, "time_source": p.time_source, "session": p.session,
            "lat": p.lat, "lon": p.lon, "gps_accuracy_m": p.gps_accuracy_m, "heading_deg": p.heading_deg,
            "width": p.width, "height": p.height, "format": p.format, "exif": p.exif, "top1": top,
            "action": "inspect" if p.model_action == "pull" and (p.exif or {}).get("gate") else p.model_action,
            "thumb": f"imports/{p.import_id}/photos/{p.id}/thumb.jpg" if p.status == "ready" else None,
        }

    def _group_json(self, g: FieldGroupRow, plants: dict[str, FieldPlantRow], imports: dict[str, str],
                    thumbs: dict[str, str], link: dict[str, Any] | None, visits_of: dict[str, list[FieldGroupRow]],
                    conflicts: set[str]) -> dict[str, Any]:
        plant = plants.get(g.plant_id)
        own = plants.get(g.own_plant_id)
        visits = sorted((v for v in visits_of.get(g.plant_id, []) if v.id != g.id), key=self._order_key)
        flags = []
        if g.n_gps == 0:
            flags.append("no_gps")
        elif g.n_gps < len(g.photo_ids):
            flags.append("partial_gps")
        if g.location_source == "nearby_photo":
            flags.append("approx_location")
        if g.start_ts is None:
            flags.append("no_time")
        if g.lat is not None and g.property_id is None:
            flags.append("outside_properties")
        if g.gps_spread_m is not None and g.gps_spread_m > 2 * self.params.max_jump_m:
            flags.append("wide_spread")
        if g.plant_id in conflicts:
            flags.append("label_conflict")
        return {
            "id": g.id, "ordinal": g.ordinal, "photo_ids": g.photo_ids,
            "plant_id": g.plant_id, "number": plant.number if plant else None,
            "own_plant_id": g.own_plant_id, "own_number": own.number if own else None,
            "link_source": g.link_source, "link_suggestion": link,
            "visits": [{"group_id": v.id, "import_id": v.import_id, "import_name": imports.get(v.import_id),
                        "session": v.session, "start": _iso(v.start_ts), "start_local": v.start_local,
                        "thumb": thumbs.get(v.id),
                        "label": (v.review or {}).get("label")} for v in visits],
            "session": g.session, "tags": g.tags, "start": _iso(g.start_ts), "end": _iso(g.end_ts),
            "start_local": g.start_local, "photographer": g.photographer,
            "location": {"lat": g.lat, "lon": g.lon, "source": g.location_source, "spread_m": g.gps_spread_m},
            "property": {"id": g.property_id, "name": self.places.names.get(g.property_id or ""),
                         "distance_m": g.property_distance_m, "source": g.property_source} if g.property_id else None,
            "suggestion": g.suggestion, "review": g.review, "notes": g.notes, "flags": flags,
        }

    def _link_suggestions(self, import_id: str, groups: list[FieldGroupRow],
                          all_groups: list[FieldGroupRow]) -> dict[str, dict[str, Any]]:
        key = (CURRENT_DATABASE.get(), import_id)
        if self._links_version == self._global_version and key in self._links:
            return self._links[key]

        def node(g: FieldGroupRow) -> LinkNode:
            gps = g.location_source == "gps"
            return LinkNode(g.id, g.import_id, g.plant_id, g.session, g.start_ts, g.lat if gps else None,
                            g.lon if gps else None, self._species(g))

        found = suggest_links([node(g) for g in groups if g.plant_id == g.own_plant_id],
                              [node(g) for g in all_groups], self.settings.link_radius_m)
        by_id = {g.id: g for g in all_groups}
        with Session(self.engine) as session:
            plants = {p.id: p.number for p in session.exec(select(FieldPlantRow)).all()}
            names = {i.id: i.name for i in session.exec(select(FieldImportRow)).all()}
        result = {}
        for group_id, s in found.items():
            target = by_id[s.group_id]
            result[group_id] = {"plant_id": s.plant_id, "number": plants.get(s.plant_id), "group_id": s.group_id,
                                "session": target.session, "start": _iso(target.start_ts),
                                "start_local": target.start_local,
                                "import_name": names.get(target.import_id), "distance_m": s.distance_m,
                                "species": self._species(target),
                                "thumb": f"imports/{target.import_id}/photos/{target.photo_ids[0]}/thumb.jpg"
                                if target.photo_ids else None}
        if self._links_version != self._global_version:
            self._links = {}
        self._links[key] = result
        self._links_version = self._global_version
        return result

    def _conflicts(self, all_groups: list[FieldGroupRow], plant_ids: set[str]) -> set[str]:
        labels: dict[str, set[str]] = {}
        for g in all_groups:
            if g.plant_id in plant_ids and g.review and g.review.get("label"):
                labels.setdefault(g.plant_id, set()).add(g.review["label"])
        return {p for p, ls in labels.items() if len(ls) > 1}

    def thumb_file(self, import_id: str, photo_id: str) -> Path:
        with Session(self.engine) as session:
            photo = session.get(FieldImportPhotoRow, photo_id)
            if photo is None or photo.import_id != import_id or photo.status != "ready":
                raise not_found("photo", photo_id)
            return self.thumb_path(photo)

    def display_file(self, import_id: str, photo_id: str) -> Path:
        with Session(self.engine) as session:
            photo = session.get(FieldImportPhotoRow, photo_id)
            if photo is None or photo.import_id != import_id or photo.status != "ready":
                raise not_found("photo", photo_id)
        path = self.display_path(photo)
        if not path.exists():
            images.atomic_write(path, images.display_jpeg(Path(photo.source_path)))
        return path

    def discard(self, import_id: str) -> dict[str, Any]:
        with self.lock, Session(self.engine) as session:
            row = self._open_import(session, import_id)
            groups = session.exec(select(FieldGroupRow).where(FieldGroupRow.import_id == import_id)).all()
            own = {g.own_plant_id for g in groups}
            linked_elsewhere = session.exec(select(FieldGroupRow).where(
                col(FieldGroupRow.plant_id).in_(own), FieldGroupRow.import_id != import_id)).all()
            if linked_elsewhere:
                raise APIError(409, "conflict", "Visits in other imports are linked to plants of this one; "
                               "unlink them first", [g.id for g in linked_elsewhere])
            for g in groups:
                session.delete(g)
            for p in session.exec(select(FieldImportPhotoRow).where(FieldImportPhotoRow.import_id == import_id)).all():
                session.delete(p)
            for plant_id in own:
                plant = session.get(FieldPlantRow, plant_id)
                if plant is not None and plant.patch_id is None:
                    session.delete(plant)
            session.delete(row)
            session.commit()
            self._global_version += 1
        shutil.rmtree(self.import_dir(import_id), ignore_errors=True)
        return {"id": import_id, "discarded": True}

    def snapshot(self, import_id: str) -> tuple[FieldImportRow, list[FieldGroupRow], dict[str, FieldImportPhotoRow]]:
        with Session(self.engine) as session:
            row = self._open_import(session, import_id)
            groups = sorted(session.exec(select(FieldGroupRow).where(FieldGroupRow.import_id == import_id)).all(),
                            key=self._order_key)
            photos = {p.id: p for p in session.exec(select(FieldImportPhotoRow).where(
                FieldImportPhotoRow.import_id == import_id)).all()}
            return row, groups, photos

    @staticmethod
    def first_local_date(photos: Iterable[FieldImportPhotoRow]) -> str:
        timed = [p for p in photos if p.taken_ts is not None and p.taken_local]
        if timed:
            return (min(timed, key=lambda p: p.taken_ts or 0).taken_local or "")[:10]
        return _now_local().strftime("%Y-%m-%d")
