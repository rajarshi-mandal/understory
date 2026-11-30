from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import shutil
import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from ..contracts import Patch
from ..db import CURRENT_DATABASE, PatchRow, PhotoRow, utcnow
from ..errors import APIError
from ..photos import InvalidPhoto, PhotoStore
from ..repository import upsert_patch_row
from ..settings import REPO_ROOT
from . import images
from .models import FieldGroupRow, FieldImportPhotoRow, FieldImportRow, FieldPlantRow
from .service import ImportService

log = logging.getLogger(__name__)

INGEST_COLUMNS = ["filename", "plant_id", "label", "property", "condition", "notes"]
EXTRA_COLUMNS = ["label_source", "session", "taken", "lat", "lng", "gps_accuracy_m", "heading_deg",
                 "exposure_time_s", "f_number", "iso", "brightness_ev", "ev100", "model", "model_suggestion",
                 "model_p", "group_id", "import_id", "camera_make", "camera_model", "focal35_mm", "zoom",
                 "sharpness", "capture_gate"]
COLUMNS = INGEST_COLUMNS + EXTRA_COLUMNS
LABEL_SOURCES = {
    "steward_confirmed": "the steward accepted the model's top suggestion",
    "steward_corrected": "the steward chose a different species than the model's top suggestion",
    "steward_labeled": "the steward labelled the plant with no model suggestion available",
    "blind": "the steward labelled the plant again blind, with no model hint: the field benchmark's ground truth",
    "unsure": "the steward could not tell; label left empty; exclude from grading",
}


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _atomic_text(path: Path, text: str) -> None:
    images.atomic_write(path, text.encode())


def _number(value: float | None, digits: int) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def _export_root(service: ImportService) -> Path:
    database = CURRENT_DATABASE.get()
    return database.with_suffix("") / "field_photos" if database is not None else service.settings.field_photos_dir


def _export_folder(service: ImportService, imp: FieldImportRow, photos: list[FieldImportPhotoRow]) -> Path:
    root = _export_root(service)
    if imp.source == "folder" and imp.folder:
        source = Path(imp.folder).resolve()
        if source.is_relative_to(root.resolve()):
            return source
    return root / service.first_local_date(photos)


def _same_file(path: Path, photo: FieldImportPhotoRow) -> bool:
    if path.stat().st_size != photo.bytes:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest() == photo.sha256


def _place_original(photo: FieldImportPhotoRow, folder: Path) -> str:
    source = Path(photo.source_path)
    if source.parent.resolve() == folder.resolve():
        return source.name
    if not source.is_file():
        return photo.filename
    stem, suffix = Path(photo.filename).stem, Path(photo.filename).suffix
    name, n = photo.filename, 1
    while (folder / name).exists():
        if _same_file(folder / name, photo):
            return name
        n += 1
        name = f"{stem}-{n}{suffix}"
    temp = folder / f".tmp-{name}"
    temp.unlink(missing_ok=True)
    try:
        os.link(source, temp)
    except OSError:
        shutil.copy2(source, temp)
    os.replace(temp, folder / name)
    return name


def _read_existing(labels: Path, import_id: str) -> tuple[list[dict[str, str]], str | None]:
    if not labels.exists():
        return [], None
    with labels.open(newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        fields = reader.fieldnames or []
    if "import_id" not in fields:
        backup = labels.with_name(f"labels.before-understory-{datetime.now(UTC):%Y%m%dT%H%M%S}.csv")
        labels.replace(backup)
        return [], f"An existing labels.csv not written by Understory was moved to {backup.name}"
    return [r for r in rows if r.get("import_id") and r.get("import_id") != import_id], None


def _check(service: ImportService, session: Session, imp: FieldImportRow, groups: list[FieldGroupRow]) -> None:
    if imp.grouped_at is None:
        raise APIError(409, "not_ready", "The photos are still being processed")
    pending = [g.id for g in groups if g.review is None]
    if pending:
        raise APIError(409, "review_incomplete",
                       f"{len(pending)} plant{'s' if len(pending) != 1 else ''} still need your review", pending)
    plant_ids = {g.plant_id for g in groups}
    labels: dict[str, set[str]] = defaultdict(set)
    for g in session.exec(select(FieldGroupRow).where(col(FieldGroupRow.plant_id).in_(plant_ids))).all():
        if g.review and g.review.get("label"):
            labels[g.plant_id].add(g.review["label"])
    conflicts = sorted(p for p, ls in labels.items() if len(ls) > 1)
    if conflicts:
        problems = [f"{p}: {', '.join(sorted(labels[p]))}" for p in conflicts]
        raise APIError(409, "label_conflict", "Visits of one plant were given different species", problems)


def _label_rows(imp: FieldImportRow, groups: list[FieldGroupRow], photos: dict[str, FieldImportPhotoRow],
                folder: Path) -> list[dict[str, str]]:
    model = imp.model or {}
    rows = []
    for g in groups:
        review = g.review or {}
        condition = ";".join([g.session] + g.tags) if g.session else ";".join(g.tags)
        top = (g.suggestion or {}).get("top") or [{}]
        for photo_id in g.photo_ids:
            photo = photos.get(photo_id)
            if photo is None or photo.status != "ready":
                continue
            name = _place_original(photo, folder)
            exif = photo.exif or {}
            rows.append({
                "filename": name,
                "plant_id": g.plant_id,
                "label": review.get("label") or "",
                "property": g.property_id or "",
                "condition": condition,
                "notes": g.notes.replace("\n", " "),
                "label_source": review.get("label_source", ""),
                "session": g.session or "",
                "taken": photo.taken_local or "",
                "lat": _number(photo.lat, 7),
                "lng": _number(photo.lon, 7),
                "gps_accuracy_m": _number(photo.gps_accuracy_m, 1),
                "heading_deg": _number(photo.heading_deg, 1),
                "exposure_time_s": _number(exif.get("exposure_time_s"), 6),
                "f_number": _number(exif.get("f_number"), 2),
                "iso": str(exif["iso"]) if exif.get("iso") else "",
                "brightness_ev": _number(exif.get("brightness_ev"), 3),
                "ev100": _number(exif.get("ev100"), 2),
                "model": model.get("name", "") if g.suggestion else "",
                "model_suggestion": top[0].get("species", ""),
                "model_p": _number(top[0].get("p"), 4),
                "group_id": g.id,
                "import_id": imp.id,
                "camera_make": exif.get("make") or "",
                "camera_model": exif.get("model") or "",
                "focal35_mm": _number(exif.get("focal35_mm"), 1),
                "zoom": _number(exif.get("zoom"), 3),
                "sharpness": _number(exif.get("sharpness"), 7),
                "capture_gate": ("pass" if exif.get("gate") == "" else exif.get("gate") or ""),
            })
    return rows


def _patch_for_plant(service: ImportService, session: Session, plant: FieldPlantRow, store: PhotoStore,
                     model: dict[str, Any] | None) -> dict[str, Any] | None:
    visits = session.exec(select(FieldGroupRow).where(FieldGroupRow.plant_id == plant.id)).all()
    labelled = [v for v in visits if v.review and v.review.get("label")]
    label = labelled[0].review["label"] if labelled else None
    existing = session.get(PatchRow, plant.patch_id) if plant.patch_id else None
    other_invasive = service.registry.is_other_invasive(label)
    if label is None or not (service.registry.is_target(label) or other_invasive):
        if existing is not None and existing.origin == "import":
            session.delete(existing)
            removed = plant.patch_id
            plant.patch_id = None
            session.add(plant)
            return {"removed": removed}
        return None
    members: list[FieldImportPhotoRow] = []
    for visit in sorted(labelled, key=ImportService._order_key):
        members += [p for p in (session.get(FieldImportPhotoRow, i) for i in visit.photo_ids)
                    if p is not None and p.status == "ready"]
    fixes = [(p.lat, p.lon) for p in members if p.lat is not None and p.lon is not None]
    if not fixes:
        fixes = [(v.lat, v.lon) for v in labelled if v.lat is not None and v.lon is not None]
    if not fixes:
        return {"skipped": plant.id, "reason": "no location (no GPS on any photo)"}
    lat = statistics.median(f[0] for f in fixes)
    lon = statistics.median(f[1] for f in fixes)
    by_hand = next((v.property_id for v in reversed(labelled)
                    if v.property_source == "steward" and v.property_id), None)
    property_id = by_hand or service.places.place(lon, lat).property_id
    times = [p for p in members if p.taken_ts is not None]
    latest = max(times, key=lambda p: p.taken_ts or 0) if times else None
    observed_at = datetime.fromisoformat(latest.taken_local) if latest and latest.taken_local else utcnow()
    first_date = service.first_local_date(members)
    patch_id = plant.patch_id or f"field-{first_date}-{plant.id.lower()}"

    patch_photos = []
    for photo in members:
        if session.get(PhotoRow, photo.id) is None:
            try:
                stored = store.save_jpeg(photo.id, service.display_file(photo.import_id, photo.id).read_bytes())
            except (InvalidPhoto, OSError, images.UnreadablePhoto) as error:
                log.warning("Photo %s not stored for patch %s: %s", photo.id, patch_id, error)
                continue
            session.add(PhotoRow(id=stored.id, filename=stored.filename, width=stored.width, height=stored.height,
                                 original_width=stored.original_width, original_height=stored.original_height,
                                 bytes=stored.bytes, sha256=stored.sha256))
        entry: dict[str, Any] = {"id": photo.id, "url": f"photos/{photo.id}.jpg",
                                 "taken_at": photo.taken_local or observed_at.isoformat()}
        if photo.heading_deg is not None:
            entry["heading_deg"] = round(photo.heading_deg, 1)
        patch_photos.append(entry)

    latest_visit = labelled[-1]
    decision = (latest_visit.suggestion or {}).get("decision") or {}
    sources = sorted({v.review["label_source"] for v in labelled})
    document = {
        "id": patch_id,
        "property_id": property_id,
        "species": label,
        "status": "active",
        "geometry": {"type": "Point", "coordinates": [round(lon, 7), round(lat, 7)]},
        "area_m2": None,
        "phenology": {"fruiting": None, "colored_leaves": None},
        "observed_at": observed_at.isoformat(),
        "photos": patch_photos,
        "decision": {
            "label": label,
            "pred_set": [label],
            "action": "dont_pull" if other_invasive else "pull",
            "alpha": None,
            "decided_by": "steward",
            "label_source": sources[0] if len(sources) == 1 else sources,
            "model": (model or {}).get("name"),
            "model_suggestion": ((latest_visit.suggestion or {}).get("top") or [{}])[0].get("species"),
            "model_action": decision.get("action"),
            "model_pred_set": decision.get("pred_set"),
            "model_alpha": decision.get("alpha"),
        },
        "source": "field",
        "notes": " ".join(v.notes for v in labelled if v.notes),
        "plant_id": plant.id,
        "visits": [{"group_id": v.id, "import_id": v.import_id, "session": v.session} for v in labelled],
    }
    if other_invasive:
        document["forecast"] = False
    patch = Patch.model_validate(document)
    existing = session.get(PatchRow, patch_id)
    session.add(upsert_patch_row(existing, patch, origin="import"))
    plant.patch_id = patch_id
    session.add(plant)
    return {"patch": {"id": patch_id, "species": label, "property_id": property_id, "plant_id": plant.id,
                      "number": plant.number, "lon": round(lon, 7), "lat": round(lat, 7),
                      "photos": len(patch_photos), "created": existing is None, "forecast": not other_invasive}}


def commit(service: ImportService, store: PhotoStore, import_id: str) -> dict[str, Any]:
    with service.lock, Session(service.engine) as session:
        imp = session.get(FieldImportRow, import_id)
        if imp is None:
            raise APIError(404, "not_found", f"No import with id {import_id!r}")
        groups = sorted(session.exec(select(FieldGroupRow).where(FieldGroupRow.import_id == import_id)).all(),
                        key=ImportService._order_key)
        photos = {p.id: p for p in session.exec(select(FieldImportPhotoRow).where(
            FieldImportPhotoRow.import_id == import_id)).all()}
        _check(service, session, imp, groups)

        ready = [p for p in photos.values() if p.status == "ready"]
        folder = _export_folder(service, imp, ready)
        folder.mkdir(parents=True, exist_ok=True)
        labels_path = folder / "labels.csv"
        existing, warning = _read_existing(labels_path, imp.id)
        rows = _label_rows(imp, groups, photos, folder)
        merged = sorted(existing + rows, key=lambda r: (r.get("taken") or "~", r["filename"]))
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(merged)
        _atomic_text(labels_path, buffer.getvalue())

        patches, removed, skipped = [], [], []
        for plant_id in sorted({g.plant_id for g in groups}):
            plant = session.get(FieldPlantRow, plant_id)
            if plant is None:
                continue
            result = _patch_for_plant(service, session, plant, store, imp.model)
            if result is None:
                continue
            if "patch" in result:
                patches.append(result["patch"])
            elif "removed" in result:
                removed.append(result["removed"])
            else:
                skipped.append(result)

        sources = Counter(r["label_source"] for r in rows)
        summary = {
            "committed_at": utcnow().isoformat().replace("+00:00", "Z"),
            "folder": _rel(folder),
            "labels_csv": _rel(labels_path),
            "rows": len(rows),
            "rows_in_file": len(merged),
            "plants": len({g.plant_id for g in groups}),
            "label_sources": dict(sources),
            "patches": patches,
            "patches_removed": removed,
            "skipped": skipped,
            "warnings": [warning] if warning else [],
        }
        sidecar = {
            "import_id": imp.id, "name": imp.name, "source": imp.source, "folder": imp.folder,
            "created_at": imp.created_at.isoformat(), "committed_at": summary["committed_at"],
            "model": imp.model, "params": imp.params, "label_sources": LABEL_SOURCES,
            "columns": {"ingest": INGEST_COLUMNS, "provenance": EXTRA_COLUMNS},
            "counts": {"photos": len(rows), "plant_groups": len(groups), **dict(sources)},
        }
        _atomic_text(folder / f"understory-import-{imp.id}.json", json.dumps(sidecar, indent=2) + "\n")

        imp.committed_at = utcnow()
        imp.commit = {**summary, "version": imp.version + 1}
        service._touch(session, import_id)
        session.add(imp)
        session.commit()
        log.info("Committed import %s: %d label rows -> %s, %d patches", import_id, len(rows), _rel(labels_path),
                 len(patches))
        return summary
