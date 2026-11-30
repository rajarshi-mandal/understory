from __future__ import annotations

import asyncio
from pathlib import Path as FilePath
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Path, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field

from ..contracts import Strict
from ..errors import APIError
from ..fieldimport.export import commit as commit_import
from ..fieldimport.service import ImportService
from ..services import Services, ServicesDep

router = APIRouter(prefix="/imports", tags=["import"])

ImportId = Annotated[str, Path(pattern=r"^imp-[0-9]{8}-[0-9a-f]{6}$", examples=["imp-20261013-3f9a1c"])]
GroupId = Annotated[str, Path(pattern=r"^imp-[0-9]{8}-[0-9a-f]{6}-g[0-9]{3,5}$")]
PhotoId = Annotated[str, Path(pattern=r"^imp-[0-9]{8}-[0-9a-f]{6}-p[0-9]{4,6}$")]
LOCAL_CLIENTS = {"127.0.0.1", "::1", "localhost", "testclient"}


class CreateImport(Strict):
    name: str | None = Field(default=None, max_length=120)


class FolderImport(Strict):
    folder: str = Field(description="Absolute path of a folder of JPEG, PNG, or HEIC photos on the API's machine")
    name: str | None = Field(default=None, max_length=120)
    recursive: bool = False


class ReviewBody(Strict):
    label: str | None = Field(default=None, description="A class key, other_native, or other_invasive")
    unsure: bool = False
    clear: bool = Field(default=False, description="Undo the review")
    notes: str | None = Field(default=None, max_length=2000)
    blind: bool = Field(default=False, description="The label comes from a blind check (no model hint): "
                                                    "label_source blind")


class ConditionBody(Strict):
    session: str | None = None
    tags: list[str] | None = None


class PropertyBody(Strict):
    property_id: str | None


class SplitBody(Strict):
    photo_ids: Annotated[list[str], Field(min_length=1)] = Field(description="Photos that become a new plant")


class MergeBody(Strict):
    with_group_id: str | None = Field(default=None, description="Default: the group photographed just before")


class LinkBody(Strict):
    plant_id: str | None = Field(description="An earlier plant (same individual, another session); null unlinks")
    source: Literal["suggested", "manual"] = "manual"


def _service(services: Services) -> ImportService:
    if services.imports is None:
        raise APIError(503, "unavailable", "Photo import is not configured")
    return services.imports


async def _groups_reply(service: ImportService, import_id: str, removed: list[str] | None = None) -> dict[str, Any]:
    state = await asyncio.to_thread(service.state, import_id)
    return {"version": state["version"], "groups": state["groups"], "summary": state["summary"],
            "removed": removed or []}


async def _store_files(service: ImportService, import_id: str, files: list[UploadFile]) -> dict[str, Any]:
    added, skipped = [], []
    for upload in files:
        result = await asyncio.to_thread(service.add_upload, import_id, upload.filename or "photo.jpg", upload.file)
        (skipped if result["status"] == "skipped" else added).append(result)
        await upload.close()
    return {"added": added, "skipped": skipped}


@router.get("", summary="Imports, newest first")
async def list_imports(services: ServicesDep) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_service(services).list_imports)


@router.get("/vision", summary="The classifier behind the suggestions: model, device, state")
def vision(services: ServicesDep) -> dict[str, Any]:
    return _service(services).vision.describe()


@router.post("", status_code=201, summary="Start an import; then POST its photos and /analyze")
async def create_import(body: CreateImport, services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    row = await asyncio.to_thread(service.create, body.name, "upload")
    return await asyncio.to_thread(service.state, row.id)


@router.post("/upload", status_code=201, summary="Create an import from uploaded photos in one request")
async def upload_import(
    services: ServicesDep,
    files: Annotated[list[UploadFile], File(description="JPEG, PNG, or HEIC photos")],
    name: Annotated[str | None, Form(max_length=120)] = None,
) -> dict[str, Any]:
    service = _service(services)
    row = await asyncio.to_thread(service.create, name, "upload")
    await _store_files(service, row.id, files)
    await asyncio.to_thread(service.finish_upload, row.id)
    return await asyncio.to_thread(service.state, row.id)


@router.post("/from-folder", status_code=201, summary="Development: import a folder on this machine")
async def folder_import(body: FolderImport, request: Request, services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    if not services.settings.folder_import:
        raise APIError(403, "forbidden", "Folder imports are switched off (UNDERSTORY_FOLDER_IMPORT=0)")
    if request.client is None or request.client.host not in LOCAL_CLIENTS:
        raise APIError(403, "forbidden", "Folder imports are only answered for clients on the API's machine")
    folder = FilePath(body.folder).expanduser()
    if not folder.is_absolute() or not folder.is_dir():
        raise APIError(422, "invalid_request", f"{body.folder!r} is not a folder (give an absolute path)")
    row = await asyncio.to_thread(service.create, body.name, "folder", folder.resolve())
    await asyncio.to_thread(service.add_folder, row.id, folder.resolve(), body.recursive)
    return await asyncio.to_thread(service.state, row.id)


@router.get("/{import_id}", summary="Everything about an import: progress, photos, plant groups, reviews")
async def get_import(import_id: ImportId, services: ServicesDep) -> dict[str, Any]:
    return await asyncio.to_thread(_service(services).state, import_id)


@router.get("/{import_id}/status", summary="Progress and version (poll this; refetch the import when it changes)")
async def import_status(import_id: ImportId, services: ServicesDep) -> dict[str, Any]:
    return await asyncio.to_thread(_service(services).status, import_id)


@router.post("/{import_id}/photos", summary="Add uploaded photos (multipart; many files per request)")
async def add_photos(
    import_id: ImportId,
    services: ServicesDep,
    files: Annotated[list[UploadFile], File(description="JPEG, PNG, or HEIC photos")],
) -> dict[str, Any]:
    return await _store_files(_service(services), import_id, files)


@router.post("/{import_id}/analyze", summary="The upload is complete: group the photos into plants")
async def analyze(import_id: ImportId, services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    await asyncio.to_thread(service.finish_upload, import_id)
    return await asyncio.to_thread(service.status, import_id)


@router.post("/{import_id}/classify", summary="Retry suggestions for photos the classifier hasn't scored")
async def classify(import_id: ImportId, services: ServicesDep) -> dict[str, Any]:
    queued = await asyncio.to_thread(_service(services).retry_classification, import_id)
    return {"queued": queued}


@router.get("/{import_id}/photos/{photo_id}/thumb.jpg", response_class=FileResponse,
            responses={200: {"content": {"image/jpeg": {}}}}, summary="480-px thumbnail")
async def thumb(import_id: ImportId, photo_id: PhotoId, services: ServicesDep) -> FileResponse:
    path = await asyncio.to_thread(_service(services).thumb_file, import_id, photo_id)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{import_id}/photos/{photo_id}/display.jpg", response_class=FileResponse,
            responses={200: {"content": {"image/jpeg": {}}}}, summary="Upright JPEG, at most 2048 px")
async def display(import_id: ImportId, photo_id: PhotoId, services: ServicesDep) -> FileResponse:
    path = await asyncio.to_thread(_service(services).display_file, import_id, photo_id)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/{import_id}/groups/{group_id}/review", summary="Confirm or correct a plant, mark it unsure, or undo")
async def review(import_id: ImportId, group_id: GroupId, body: ReviewBody, services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    await asyncio.to_thread(service.review, import_id, group_id, label=body.label, unsure=body.unsure,
                            clear=body.clear, notes=body.notes, blind=body.blind)
    return await _groups_reply(service, import_id)


@router.post("/{import_id}/groups/{group_id}/condition", summary="Session and condition tags of a plant visit")
async def condition(import_id: ImportId, group_id: GroupId, body: ConditionBody,
                    services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    await asyncio.to_thread(service.set_condition, import_id, group_id, body.session, body.tags)
    return await _groups_reply(service, import_id)


@router.post("/{import_id}/groups/{group_id}/property", summary="Set the property of a plant without GPS")
async def set_property(import_id: ImportId, group_id: GroupId, body: PropertyBody,
                       services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    await asyncio.to_thread(service.set_property, import_id, group_id, body.property_id)
    return await _groups_reply(service, import_id)


@router.post("/{import_id}/groups/{group_id}/split", summary="Split photos off into a new plant")
async def split(import_id: ImportId, group_id: GroupId, body: SplitBody, services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    await asyncio.to_thread(service.split, import_id, group_id, body.photo_ids)
    return await _groups_reply(service, import_id)


@router.post("/{import_id}/groups/{group_id}/merge", summary="Merge with the previous plant (or another one)")
async def merge(import_id: ImportId, group_id: GroupId, body: MergeBody, services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    _, removed = await asyncio.to_thread(service.merge, import_id, group_id, body.with_group_id)
    return await _groups_reply(service, import_id, removed)


@router.post("/{import_id}/groups/{group_id}/link", summary="Same plant as an earlier session's, or unlink")
async def link(import_id: ImportId, group_id: GroupId, body: LinkBody, services: ServicesDep) -> dict[str, Any]:
    service = _service(services)
    await asyncio.to_thread(service.link, import_id, group_id, body.plant_id, body.source)
    return await _groups_reply(service, import_id)


@router.get("/{import_id}/groups/{group_id}/candidates", summary="Plants to link a visit to, nearest first")
async def candidates(import_id: ImportId, group_id: GroupId, services: ServicesDep,
                     q: Annotated[str, Query(max_length=60)] = "") -> list[dict[str, Any]]:
    return await asyncio.to_thread(_service(services).plant_candidates, import_id, group_id, q)


@router.post("/{import_id}/commit", summary="Reviewed plants → Patch records + a labels file")
async def commit(import_id: ImportId, services: ServicesDep) -> dict[str, Any]:
    return await asyncio.to_thread(commit_import, _service(services), services.photos, import_id)


@router.post("/{import_id}/discard", summary="Forget an import (committed patches and labels stay)")
async def discard(import_id: ImportId, services: ServicesDep) -> dict[str, Any]:
    return await asyncio.to_thread(_service(services).discard, import_id)
