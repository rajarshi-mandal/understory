from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from pydantic import ValidationError
from sqlalchemy import delete
from sqlalchemy.engine import Engine
from sqlmodel import Session

from .contracts import Patch
from .db import OccurrenceRow, PatchRow, PhotoRow, PropertyRow, SeedLayer, TrailPropertyLink, TrailRow, utcnow
from .geo import bbox_of_geometry
from .photos import InvalidPhoto, PhotoStore
from .repository import upsert_patch_row
from .settings import Settings

log = logging.getLogger(__name__)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _features(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text())["features"]


def _property_rows(features: list[dict[str, Any]]) -> list[PropertyRow]:
    rows = []
    for f in features:
        p = f["properties"]
        min_lon, min_lat, max_lon, max_lat = bbox_of_geometry(f["geometry"])
        rows.append(PropertyRow(
            id=p["id"], name=p["name"], town=p.get("town", ""), area_m2=float(p["area_m2"]), geometry=f["geometry"],
            properties=p, min_lon=min_lon, min_lat=min_lat, max_lon=max_lon, max_lat=max_lat,
        ))
    return rows


def _trail_rows(features: list[dict[str, Any]]) -> list[TrailRow | TrailPropertyLink]:
    rows: list[TrailRow | TrailPropertyLink] = []
    for f in features:
        p = f["properties"]
        trail_id = str(f.get("id") or p["id"])
        rows.append(TrailRow(id=trail_id, name=p.get("name"), geometry=f["geometry"], properties=p))
        property_ids = sorted(set(p.get("property_ids") or []))
        rows.extend(TrailPropertyLink(trail_id=trail_id, property_id=pid) for pid in property_ids)
    return rows


def _occurrence_rows(features: list[dict[str, Any]]) -> list[OccurrenceRow]:
    rows = []
    for f in features:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"][:2]
        rows.append(OccurrenceRow(
            id=str(f.get("id") or p["id"]), species=p.get("species"), lon=float(lon), lat=float(lat),
            property_id=p.get("property_id"), observed_on=p.get("observed_on"), properties=p,
        ))
    return rows


LAYERS = {
    "properties": ("properties.geojson", _property_rows, (PropertyRow,)),
    "trails": ("trails.geojson", _trail_rows, (TrailPropertyLink, TrailRow)),
    "occurrences": ("occurrences.geojson", _occurrence_rows, (OccurrenceRow,)),
}


def seed_reference_layer(session: Session, layer: str, directory: Path) -> str:
    filename, build, tables = LAYERS[layer]
    path = directory / filename
    if not path.exists():
        log.warning("Seed layer %s: %s not found; skipped", layer, path)
        return "missing"
    sha = file_sha256(path)
    current = session.get(SeedLayer, layer)
    if current is not None and current.sha256 == sha:
        return "unchanged"
    rows = build(_features(path))
    for table in tables:
        session.exec(delete(table))
    session.add_all(rows)
    count = sum(1 for r in rows if not isinstance(r, TrailPropertyLink))
    if current is None:
        session.add(SeedLayer(layer=layer, sha256=sha, rows=count))
    else:
        current.sha256, current.rows, current.seeded_at = sha, count, utcnow()
    session.commit()
    log.info("Seed layer %s: loaded %d rows from %s", layer, count, path.name)
    return "loaded"


def _import_seed_photos(patch: Patch, settings: Settings, photos: PhotoStore, session: Session) -> None:
    data_root = settings.data_dir.resolve()
    for photo in patch.photos:
        if urlparse(photo.url).scheme:
            continue
        source = (data_root.parent / unquote(photo.url)).resolve()
        if not source.is_relative_to(data_root) or not source.is_file():
            continue
        if session.get(PhotoRow, photo.id) is None:
            try:
                stored = photos.save_jpeg(photo.id, source.read_bytes())
            except InvalidPhoto as error:
                log.warning("Seed photo %s (%s) not imported: %s", photo.id, source.name, error)
                continue
            session.add(PhotoRow(id=stored.id, filename=stored.filename, width=stored.width, height=stored.height,
                                 original_width=stored.original_width, original_height=stored.original_height,
                                 bytes=stored.bytes, sha256=stored.sha256))
        photo.url = f"photos/{photo.id}.jpg"


def seed_patches(session: Session, settings: Settings, photos: PhotoStore) -> int:
    path = settings.lexington_dir / "patches_seed.geojson"
    if not path.exists():
        log.warning("No seed patches at %s", path)
        return 0
    inserted = 0
    for feature in _features(path):
        document = {**feature["properties"], "geometry": feature["geometry"]}
        document.setdefault("id", feature.get("id"))
        try:
            patch = Patch.model_validate(document)
        except ValidationError as error:
            log.warning("Seed patch %s rejected: %s", document.get("id"), error)
            continue
        if session.get(PatchRow, patch.id) is not None:
            continue
        _import_seed_photos(patch, settings, photos, session)
        session.add(upsert_patch_row(None, patch, origin="seed"))
        inserted += 1
    session.commit()
    if inserted:
        log.info("Seeded %d field patches from %s", inserted, path.name)
    return inserted


def seed_database(engine: Engine, settings: Settings, photos: PhotoStore) -> dict[str, Any]:
    report: dict[str, Any] = {}
    with Session(engine) as session:
        for layer in LAYERS:
            report[layer] = seed_reference_layer(session, layer, settings.lexington_dir)
        report["patches_inserted"] = seed_patches(session, settings, photos)
    return report
