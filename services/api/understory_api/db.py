from __future__ import annotations

import sqlite3
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Column, event, inspect, make_url, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import Field, SQLModel, create_engine

JSONType = JSON().with_variant(JSONB(), "postgresql")

CURRENT_DATABASE: ContextVar[Path | None] = ContextVar("understory_current_database", default=None)


def utcnow() -> datetime:
    return datetime.now(UTC)


def json_column(nullable: bool = False) -> Any:
    return Field(default=None, sa_column=Column(JSONType, nullable=nullable))


class PropertyRow(SQLModel, table=True):
    __tablename__ = "property"

    id: str = Field(primary_key=True)
    name: str
    town: str
    area_m2: float
    geometry: dict = json_column()
    properties: dict = json_column()
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float


class TrailRow(SQLModel, table=True):
    __tablename__ = "trail"

    id: str = Field(primary_key=True)
    name: str | None = None
    geometry: dict = json_column()
    properties: dict = json_column()


class TrailPropertyLink(SQLModel, table=True):
    __tablename__ = "trail_property"

    trail_id: str = Field(primary_key=True, foreign_key="trail.id")
    property_id: str = Field(primary_key=True, index=True)


class PatchRow(SQLModel, table=True):
    __tablename__ = "patch"

    id: str = Field(primary_key=True)
    property_id: str | None = Field(default=None, index=True)
    species: str = Field(index=True)
    status: str = Field(index=True)
    source: str
    observed_at: datetime
    lon: float
    lat: float
    document: dict = json_column()
    origin: str = "client"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class VisitRow(SQLModel, table=True):
    __tablename__ = "visit"

    id: str = Field(primary_key=True)
    patch_id: str = Field(index=True)
    at: datetime = Field(index=True)
    action: str
    effort_person_min: int
    document: dict = json_column()
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class PhotoRow(SQLModel, table=True):
    __tablename__ = "photo"

    id: str = Field(primary_key=True)
    filename: str
    width: int
    height: int
    original_width: int
    original_height: int
    bytes: int
    sha256: str
    uploaded_at: datetime = Field(default_factory=utcnow)


class OccurrenceRow(SQLModel, table=True):
    __tablename__ = "occurrence"

    id: str = Field(primary_key=True)
    species: str | None = Field(default=None, index=True)
    lon: float = Field(index=True)
    lat: float
    property_id: str | None = Field(default=None, index=True)
    observed_on: str | None = None
    properties: dict = json_column()


class SeedLayer(SQLModel, table=True):
    __tablename__ = "seed_layer"

    layer: str = Field(primary_key=True)
    sha256: str
    rows: int
    seeded_at: datetime = Field(default_factory=utcnow)


def make_engine(url: str, routed: bool = False) -> Engine:
    if url.startswith("sqlite") and routed:
        main = Path(str(make_url(url).database))

        def connect() -> sqlite3.Connection:
            return sqlite3.connect(str(CURRENT_DATABASE.get() or main), check_same_thread=False, timeout=30)

        engine = create_engine(url, creator=connect, poolclass=NullPool)
    elif url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

        return engine
    return create_engine(url, pool_pre_ping=True)


def create_tables(engine: Engine) -> None:
    SQLModel.metadata.create_all(engine)
    add_missing_columns(engine)


def add_missing_columns(engine: Engine) -> None:
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table in SQLModel.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing and column.nullable:
                    kind = column.type.compile(dialect=engine.dialect)
                    connection.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {kind}'))
