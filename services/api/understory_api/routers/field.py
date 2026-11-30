from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Body, Path, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from ..contracts import ID_PATTERN, PHOTO_ID_PATTERN, FeatureCollection, Patch, PhotoReceipt, Visit
from ..db import PatchRow, PhotoRow, VisitRow, utcnow
from ..errors import APIError, not_found, validation_problems
from ..photos import MAX_UPLOAD_BYTES, InvalidPhoto
from ..repository import patch_feature, patch_from_row, upsert_patch_row, upsert_visit_row, visit_json
from ..services import Services, ServicesDep, SessionDep
from .layers import GeoJSONResponse

router = APIRouter(tags=["field"])

PatchId = Annotated[str, Path(pattern=ID_PATTERN, examples=["patch-3f2a9c1e"])]
PhotoId = Annotated[str, Path(pattern=PHOTO_ID_PATTERN, examples=["photo-9b1d2c7a"])]
CREATED = {201: {"description": "Created (the first PUT of this id); later PUTs answer 200"}}


@router.get("/patches", response_class=GeoJSONResponse, responses={200: {"model": FeatureCollection}},
            summary="Patches as GeoJSON Features (the shape of patches_seed.geojson)")
def list_patches(
    session: SessionDep,
    property_id: str | None = None,
    status: Annotated[str | None, Query(description="Comma-separated, e.g. active,treated")] = None,
    species: Annotated[str | None, Query(description="Comma-separated species keys")] = None,
) -> GeoJSONResponse:
    statement = select(PatchRow)
    if property_id is not None:
        statement = statement.where(PatchRow.property_id == property_id)
    if status:
        statement = statement.where(col(PatchRow.status).in_([s.strip() for s in status.split(",")]))
    if species:
        statement = statement.where(col(PatchRow.species).in_([s.strip() for s in species.split(",")]))
    rows = session.exec(statement.order_by(col(PatchRow.observed_at).desc(), col(PatchRow.id))).all()
    return GeoJSONResponse({"type": "FeatureCollection", "features": [patch_feature(patch_from_row(r)) for r in rows]})


@router.get("/patches/{patch_id}", response_model=Patch, summary="One patch (the flat Patch contract)")
def get_patch(patch_id: PatchId, session: SessionDep) -> Patch:
    row = session.get(PatchRow, patch_id)
    if row is None:
        raise not_found("patch", patch_id)
    return patch_from_row(row)


def _flatten(body: dict[str, Any]) -> dict[str, Any]:
    if body.get("type") != "Feature":
        return body
    flat = {**(body.get("properties") or {}), "geometry": body.get("geometry")}
    if "id" not in flat and body.get("id") is not None:
        flat["id"] = body["id"]
    return flat


def _merge_decision(existing: PatchRow | None, incoming: Any) -> Any:
    stored = (existing.document or {}).get("decision") if existing is not None else None
    if not isinstance(stored, dict) or not isinstance(incoming, dict) or stored.get("label") != incoming.get("label"):
        return incoming
    return {**stored, **incoming}


@router.put(
    "/patches/{patch_id}", response_model=Patch, responses=CREATED, summary="Create or replace a patch",
    openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
        "schema": {"$ref": "#/components/schemas/Patch"}}}}},
)
def put_patch(
    patch_id: PatchId,
    body: Annotated[dict[str, Any], Body()],
    response: Response,
    session: SessionDep,
    services: ServicesDep,
) -> Patch:
    document = dict(_flatten(body))
    document.setdefault("id", patch_id)
    if document["id"] != patch_id:
        raise APIError(422, "invalid_request", f"body id {document['id']!r} does not match the URL id {patch_id!r}")
    if "decision" in document:
        document["decision"] = _merge_decision(session.get(PatchRow, patch_id), document["decision"])
    try:
        patch = Patch.model_validate(document)
    except ValidationError as error:
        problems = validation_problems(error)
        raise APIError(422, "invalid_request", "; ".join(problems[:3]), problems) from error
    if patch.property_id is None:
        patch.property_id = services.locator.locate(*patch.representative_lonlat())

    for attempt in range(2):
        existing = session.get(PatchRow, patch_id)
        session.add(upsert_patch_row(existing, patch, origin="client"))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            if attempt:
                raise
            continue
        response.status_code = 201 if existing is None else 200
        return patch
    raise AssertionError("unreachable")


@router.get("/patches/{patch_id}/visits", response_model=list[Visit], summary="A patch's visits, newest first")
def list_visits(patch_id: PatchId, session: SessionDep) -> list[dict[str, Any]]:
    rows = session.exec(select(VisitRow).where(VisitRow.patch_id == patch_id)
                        .order_by(col(VisitRow.at).desc(), col(VisitRow.id))).all()
    if not rows and session.get(PatchRow, patch_id) is None:
        raise not_found("patch", patch_id)
    return [visit_json(r) for r in rows]


@router.put("/visits/{visit_id}", response_model=Visit, responses=CREATED, summary="Create or replace a visit")
def put_visit(visit_id: PatchId, visit: Visit, response: Response, session: SessionDep) -> Visit:
    if visit.id != visit_id:
        raise APIError(422, "invalid_request", f"body id {visit.id!r} does not match the URL id {visit_id!r}")
    for attempt in range(2):
        existing = session.get(VisitRow, visit_id)
        session.add(upsert_visit_row(existing, visit))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            if attempt:
                raise
            continue
        response.status_code = 201 if existing is None else 200
        return visit
    raise AssertionError("unreachable")


@router.get("/visits/{visit_id}", response_model=Visit, summary="One visit")
def get_visit(visit_id: PatchId, session: SessionDep) -> dict[str, Any]:
    row = session.get(VisitRow, visit_id)
    if row is None:
        raise not_found("visit", visit_id)
    return visit_json(row)


def _store_photo(services: Services, photo_id: str, data: bytes) -> tuple[PhotoReceipt, bool]:
    try:
        stored = services.photos.save_jpeg(photo_id, data)
    except InvalidPhoto as error:
        raise APIError(422, "invalid_photo", str(error)) from error
    with Session(services.engine) as session:
        row = session.get(PhotoRow, photo_id)
        created = row is None
        row = row or PhotoRow(id=photo_id, filename=stored.filename, width=0, height=0, original_width=0,
                              original_height=0, bytes=0, sha256="")
        row.filename, row.width, row.height = stored.filename, stored.width, stored.height
        row.original_width, row.original_height = stored.original_width, stored.original_height
        row.bytes, row.sha256, row.uploaded_at = stored.bytes, stored.sha256, utcnow()
        session.add(row)
        session.commit()
    receipt = PhotoReceipt(id=photo_id, url=f"photos/{photo_id}.jpg", width=stored.width, height=stored.height,
                           original_width=stored.original_width, original_height=stored.original_height,
                           bytes=stored.bytes, sha256=stored.sha256, downscaled=stored.downscaled)
    return receipt, created


@router.put(
    "/photos/{photo_id}.jpg", response_model=PhotoReceipt, responses=CREATED,
    summary="Upload a JPEG (raw body); stored downscaled to at most 2048 px",
    openapi_extra={"requestBody": {"required": True, "content": {"image/jpeg": {
        "schema": {"type": "string", "format": "binary"}}}}},
)
async def put_photo(photo_id: PhotoId, request: Request, response: Response, services: ServicesDep) -> PhotoReceipt:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in {"image/jpeg", "image/jpg", "application/octet-stream", ""}:
        raise APIError(415, "unsupported_media_type", f"send the photo as image/jpeg, not {content_type}")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
        raise APIError(413, "too_large", f"photos are limited to {MAX_UPLOAD_BYTES} bytes")
    data = await request.body()
    receipt, created = await asyncio.to_thread(_store_photo, services, photo_id, data)
    response.status_code = 201 if created else 200
    return receipt


@router.get("/photos/{photo_id}.jpg", response_class=FileResponse, summary="Download a stored photo",
            responses={200: {"content": {"image/jpeg": {}}}})
def get_photo(photo_id: PhotoId, services: ServicesDep) -> FileResponse:
    path = services.photos.path(photo_id)
    if not path.is_file():
        raise not_found("photo", photo_id)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})
