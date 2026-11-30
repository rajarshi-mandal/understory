from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from ..db import json_column, utcnow

JSON_OR_NULL = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")


def optional_json() -> Any:
    return Field(default=None, sa_column=Column(JSON_OR_NULL, nullable=True))


class FieldImportRow(SQLModel, table=True):
    __tablename__ = "field_import"

    id: str = Field(primary_key=True)
    name: str
    source: str
    folder: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    upload_complete: bool = False
    grouped_at: datetime | None = None
    committed_at: datetime | None = None
    version: int = 0
    params: dict = json_column()
    model: dict | None = optional_json()
    commit: dict | None = optional_json()


class FieldImportPhotoRow(SQLModel, table=True):
    __tablename__ = "field_import_photo"

    id: str = Field(primary_key=True)
    import_id: str = Field(index=True)
    seq: int
    filename: str
    folder: str | None = None
    source_path: str
    sha256: str = Field(index=True)
    bytes: int
    status: str = "pending"
    error: str | None = None
    duplicate_of: str | None = None
    format: str | None = None
    width: int | None = None
    height: int | None = None
    taken_ts: float | None = Field(default=None, index=True)
    taken_local: str | None = None
    time_source: str | None = None
    session: str | None = None
    lat: float | None = None
    lon: float | None = None
    gps_accuracy_m: float | None = None
    heading_deg: float | None = None
    altitude_m: float | None = None
    exif: dict | None = optional_json()
    photographer: str | None = None
    probs: list | None = optional_json()
    model_action: str | None = None
    embedding: str | None = None
    classified_at: datetime | None = None
    group_id: str | None = Field(default=None, index=True)


class FieldGroupRow(SQLModel, table=True):
    __tablename__ = "field_group"

    id: str = Field(primary_key=True)
    import_id: str = Field(index=True)
    ordinal: int
    photo_ids: list = json_column()
    own_plant_id: str
    plant_id: str = Field(index=True)
    link_source: str | None = None
    session: str | None = None
    tags: list = json_column()
    start_ts: float | None = None
    end_ts: float | None = None
    start_local: str | None = None
    lat: float | None = None
    lon: float | None = None
    photographer: str | None = None
    location_source: str | None = None
    gps_spread_m: float | None = None
    n_gps: int = 0
    property_id: str | None = None
    property_distance_m: float | None = None
    property_source: str | None = None
    suggestion: dict | None = optional_json()
    review: dict | None = optional_json()
    notes: str = ""


class FieldPlantRow(SQLModel, table=True):
    __tablename__ = "field_plant"

    id: str = Field(primary_key=True)
    number: int = Field(index=True, unique=True)
    created_at: datetime = Field(default_factory=utcnow)
    patch_id: str | None = None
