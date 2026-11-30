from __future__ import annotations

from datetime import datetime

from sqlmodel import Field, SQLModel

from ..db import json_column, utcnow


class VolunteerRow(SQLModel, table=True):
    __tablename__ = "volunteer"

    id: str = Field(primary_key=True)
    name: str
    role: str = "steward"
    skills: list = json_column()
    color: str
    active: bool = True
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class WorkdayRow(SQLModel, table=True):
    __tablename__ = "workday"

    id: str = Field(primary_key=True)
    title: str
    date: str = Field(index=True)
    start_time: str
    property_ids: list = json_column()
    leader_id: str
    volunteer_ids: list = json_column()
    minutes_available: int
    status: str = Field(default="draft", index=True)
    plan: dict | None = json_column(nullable=True)
    plan_request: dict | None = json_column(nullable=True)
    join_code: str | None = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=utcnow)
    published_at: datetime | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    ended_by: str | None = None
    summary: dict | None = json_column(nullable=True)
    demo: bool = False


class WorkdayTaskRow(SQLModel, table=True):
    __tablename__ = "workday_task"

    workday_id: str = Field(primary_key=True)
    patch_id: str = Field(primary_key=True)
    volunteer_id: str = Field(index=True)
    seq: int
    status: str = "pending"
    updated_at: datetime = Field(default_factory=utcnow)
    visit_id: str | None = None
    note: str | None = None
    started_at: datetime | None = None
    done_at: datetime | None = None
    updated_by: str | None = None
    demo: bool = False
    visit_recorded: bool = False
    patch_status_before: str | None = None
    statuses_before: dict | None = json_column(nullable=True)
    group_id: str | None = None


class WorkdayParticipantRow(SQLModel, table=True):
    __tablename__ = "workday_participant"

    workday_id: str = Field(primary_key=True)
    volunteer_id: str = Field(primary_key=True)
    sharing: bool = False
    sharing_changed_at: datetime | None = None
    assignment_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    demo: bool = False
    walk_m: float = 0.0
    ping_count: int = 0
    first_ping_at: datetime | None = None
    last_ping_at: datetime | None = None
    last_lat: float | None = None
    last_lon: float | None = None
    last_accuracy_m: float | None = None
    last_heading_deg: float | None = None
    anchor_lat: float | None = None
    anchor_lon: float | None = None
    anchor_accuracy_m: float | None = None
    anchor_at: datetime | None = None


class LocationPingRow(SQLModel, table=True):
    __tablename__ = "location_ping"

    id: int | None = Field(default=None, primary_key=True)
    workday_id: str = Field(index=True)
    volunteer_id: str
    lat: float
    lon: float
    accuracy_m: float
    heading_deg: float | None = None
    at: datetime
    received_at: datetime = Field(default_factory=utcnow)
    demo: bool = False


class WorkdayMessageRow(SQLModel, table=True):
    __tablename__ = "workday_message"

    id: str = Field(primary_key=True)
    workday_id: str = Field(index=True)
    from_id: str
    to_id: str | None = None
    kind: str = "text"
    body: str = ""
    photo_id: str | None = None
    lat: float | None = None
    lon: float | None = None
    at: datetime = Field(index=True)
    received_at: datetime = Field(default_factory=utcnow)
    read_by: list = json_column()
    demo: bool = False


class ReminderRow(SQLModel, table=True):
    __tablename__ = "reminder"

    id: str = Field(primary_key=True)
    patch_id: str = Field(index=True)
    property_id: str | None = Field(default=None, index=True)
    species: str
    due_date: str = Field(index=True)
    kind: str
    message: str
    status: str = Field(default="open", index=True)
    rule: str
    source_visit_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    resolved_by: str | None = None


LIVE_TABLES = [VolunteerRow, WorkdayRow, WorkdayTaskRow, WorkdayParticipantRow, LocationPingRow, WorkdayMessageRow,
               ReminderRow]
