from __future__ import annotations

import re
from datetime import date as Date
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field, field_validator, model_validator

from ..contracts import ID_PATTERN, PHOTO_ID_PATTERN, Skill, Strict, Timestamp

Id = Annotated[str, Field(pattern=ID_PATTERN, examples=["v-maya"])]
Role = Literal["steward", "lead", "coordinator"]
WorkdayStatus = Literal["draft", "published", "live", "done"]
TaskState = Literal["pending", "in_progress", "done", "skipped"]
MessageKind = Literal["text", "help", "found", "status"]
ReminderKind = Literal["revisit_resprout", "seasonal", "fruiting"]
ReminderStatus = Literal["open", "done", "dismissed"]

HEX_COLOR = r"^#[0-9A-Fa-f]{6}$"
START_TIME = re.compile(r"^(?P<h>[01]\d|2[0-3]):(?P<m>[0-5]\d)(?::(?P<s>[0-5]\d))?(?P<tz>Z|[+-]\d{2}:\d{2})?$")


def _unique(values: list[str], what: str) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError(f"{what} must be unique")
    return values


def _start_time(value: str) -> str:
    if not START_TIME.match(value.strip()):
        raise ValueError("start_time must look like 09:00, 09:00:00 or 09:00:00-04:00")
    return value.strip()


class VolunteerIn(Strict):
    id: Id | None = None
    name: Annotated[str, Field(min_length=1, max_length=80)]
    role: Role = "steward"
    skills: list[Skill] = Field(default_factory=list)
    color: Annotated[str, Field(pattern=HEX_COLOR)] | None = None
    active: bool = True

    @field_validator("name")
    @classmethod
    def _trim(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @field_validator("skills")
    @classmethod
    def _dedupe(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class Volunteer(Strict):
    id: str
    name: str
    role: Role
    skills: list[Skill]
    color: str
    active: bool


class WorkdayCreate(Strict):
    title: Annotated[str, Field(max_length=120)] | None = None
    date: Date
    start_time: str = Field(default="09:00", examples=["09:00", "09:00:00-04:00"],
                            description="Wall-clock start in Lexington, HH:MM, optionally with seconds and offset")
    property_ids: Annotated[list[str], Field(min_length=1, max_length=10)]
    leader_id: Id
    volunteer_ids: Annotated[list[Id], Field(min_length=1, max_length=50)]
    minutes_available: Annotated[int, Field(ge=15, le=12 * 60)]

    @field_validator("start_time")
    @classmethod
    def _valid_start(cls, value: str) -> str:
        return _start_time(value)

    @field_validator("property_ids")
    @classmethod
    def _unique_properties(cls, value: list[str]) -> list[str]:
        return _unique(value, "property ids")

    @field_validator("volunteer_ids")
    @classmethod
    def _unique_volunteers(cls, value: list[str]) -> list[str]:
        return _unique(value, "volunteer ids")


class WorkdayReplan(Strict):
    title: Annotated[str, Field(max_length=120)] | None = None
    date: Date | None = None
    start_time: str | None = None
    property_ids: Annotated[list[str], Field(min_length=1, max_length=10)] | None = None
    leader_id: Id | None = None
    volunteer_ids: Annotated[list[Id], Field(min_length=1, max_length=50)] | None = None
    minutes_available: Annotated[int, Field(ge=15, le=12 * 60)] | None = None

    @field_validator("start_time")
    @classmethod
    def _valid_start(cls, value: str | None) -> str | None:
        return None if value is None else _start_time(value)


class CrewMember(Strict):
    id: str
    name: str
    role: Role
    color: str
    skills: list[Skill]
    sharing: bool = Field(description="additive: opted in to location sharing for this workday")
    assignment_seen_at: Timestamp | None = Field(description="additive: when their phone last fetched the assignment")


class TaskStatus(Strict):
    workday_id: str
    patch_id: str
    volunteer_id: str = Field(description="The first member of the group whose route has this stop")
    status: TaskState
    updated_at: Timestamp
    visit_id: str | None = None
    note: str | None = None
    seq: int = Field(description="additive: position in the group's route, from 1")
    started_at: Timestamp | None = Field(default=None, description="additive")
    done_at: Timestamp | None = Field(default=None, description="additive")
    group_id: str | None = Field(
        default=None, description="additive: the work group whose route has this stop; any member may update it")


class PatchPoint(Strict):
    id: str
    property_id: str | None
    species: str
    status: str
    lon: float
    lat: float
    area_m2: float | None


class Assignment(Strict):
    volunteer_id: str
    route: dict[str, Any] | None = Field(
        description="The PlanRoute of this volunteer's work group, walked together (null: no stops today)")
    tasks: list[TaskStatus] = Field(description="The group's tasks")
    patches: list[PatchPoint]
    group_id: str | None = Field(default=None, description="additive: this volunteer's work group")


class Workday(Strict):
    id: str
    title: str
    date: Date
    start_time: str = Field(description="HH:MM:SS with Lexington's UTC offset on that date, e.g. 09:00:00-04:00")
    property_ids: list[str]
    leader_id: str
    volunteer_ids: list[str]
    minutes_available: int
    status: WorkdayStatus
    plan: dict[str, Any] | None = Field(description="The PlanResponse of POST /plan")
    join_code: str | None = Field(description="Set when published; null for callers without the code or the key")
    created_at: Timestamp
    published_at: Timestamp | None = None
    started_at: Timestamp | None = None
    ended_at: Timestamp | None = None
    starts_at: Timestamp = Field(description="additive: date + start_time as a timestamp")
    ends_at: Timestamp = Field(description="additive: starts_at + minutes_available")
    volunteers: list[CrewMember] = Field(description="additive: the leader and crew")
    assignment: Assignment | None = Field(
        default=None, description="additive: the requester's route and tasks (`?volunteer_id=`)")
    demo: bool = Field(default=False, description="additive: the replay tool has acted on this workday")


class WorkdayDetail(Workday):
    tasks: list[TaskStatus] = Field(description="additive: every TaskStatus, in route order")
    patches: list[PatchPoint] = Field(description="additive: every planned patch")
    nodes: dict[str, tuple[float, float]] = Field(
        description="additive: [lon, lat] of every trail node the routes start, stop, or end at")
    summary: dict[str, Any] | None = Field(description="additive: aggregates stored by `end` (raw pings are deleted)")
    ended_by: Literal["leader", "auto"] | None = None


class TaskUpdate(Strict):
    status: TaskState
    note: Annotated[str, Field(max_length=2000)] | None = None
    visit_id: Id | None = Field(default=None, description="The phone's own Visit, if it recorded one")
    volunteer_id: Id | None = Field(
        default=None, description="additive: who is updating (default the task's volunteer_id); must be a member of "
        "the task's group")
    action: Literal["removed", "treated"] | None = Field(
        default=None, description="additive: the Visit's action; default `treated` for herbicide tasks, else `removed`")


class LocationPing(Strict):
    workday_id: str
    volunteer_id: Id
    lat: Annotated[float, Field(ge=-90, le=90)]
    lon: Annotated[float, Field(ge=-180, le=180)]
    accuracy_m: Annotated[float, Field(ge=0, le=100_000)]
    heading_deg: Annotated[float, Field(ge=0, le=360)] | None = None
    at: Timestamp


class LocationReceipt(Strict):
    workday_id: str
    accepted: int
    dropped: int = Field(description="Pings outside the live window (stale or from the future)")


class SharingIn(Strict):
    volunteer_id: Id
    sharing: bool


class Sharing(Strict):
    workday_id: str
    volunteer_id: str
    sharing: bool
    changed_at: Timestamp


class MessageIn(Strict):
    id: Id | None = Field(default=None, description="additive: a client id makes retries idempotent")
    from_id: Id
    to_id: Id | None = None
    kind: MessageKind = "text"
    body: Annotated[str, Field(max_length=2000)] = ""
    photo_id: Annotated[str, Field(pattern=PHOTO_ID_PATTERN)] | None = None
    lat: Annotated[float, Field(ge=-90, le=90)] | None = None
    lon: Annotated[float, Field(ge=-180, le=180)] | None = None
    at: AwareDatetime | None = Field(default=None, description="additive: when it was written (default: received)")

    @model_validator(mode="after")
    def _complete(self) -> MessageIn:
        if not self.body.strip() and self.photo_id is None:
            raise ValueError("a message needs a body or a photo")
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon go together")
        return self


class Message(Strict):
    id: str
    workday_id: str
    from_id: str
    to_id: str | None
    kind: MessageKind
    body: str
    photo_id: str | None = None
    lat: float | None = None
    lon: float | None = None
    at: Timestamp
    read_by: list[str]
    photo_url: str | None = Field(default=None, description="additive: photos/<photo_id>.jpg on this API")


class ReadIn(Strict):
    volunteer_id: Id


class VolunteerProgress(Strict):
    volunteer_id: str
    done: int = Field(description="Done tasks of the volunteer's group")
    total: int
    last_seen_at: Timestamp | None
    last_lat: float | None = Field(description="Leader and coordinator only; null for everyone else")
    last_lon: float | None
    in_progress: int = Field(description="additive")
    sharing: bool = Field(description="additive")
    walk_m: float = Field(description="additive: distance walked, from the pings")
    group_id: str | None = Field(default=None, description="additive: the volunteer's work group")


class GroupProgress(Strict):
    group_id: str
    volunteer_ids: list[str]
    done: int
    total: int
    in_progress: int


class Progress(Strict):
    workday_id: str
    tasks_total: int
    tasks_done: int
    tasks_in_progress: int
    person_min_worked: float = Field(description="Effort of finished tasks: measured on phones, planned for replays")
    walk_m: float
    prevented_m2_done: float = Field(description="Sum of the done tasks' stand-alone value_m2 (additive)")
    prevented_m2_planned: float = Field(description="Sum of every planned task's value_m2 (additive)")
    per_volunteer: list[VolunteerProgress]
    per_group: list[GroupProgress] = Field(default_factory=list, description="additive: progress of each work group")
    updated_at: Timestamp
    tasks_skipped: int = Field(description="additive")
    prevented_m2_method: Literal["additive"] = Field(
        default="additive", description="additive: both prevented_m2 fields add stand-alone patch values")
    prevented_m2_planned_joint: float | None = Field(
        description="additive: the plan's joint simulation of the whole selected set (metrics.prevented_m2_5yr)")
    prevented_m2_planned_joint_ci90: tuple[float, float] | None = Field(description="additive: its 90% interval")
    status: WorkdayStatus = Field(description="additive: the workday's status")


class Reminder(Strict):
    id: str
    patch_id: str
    property_id: str | None
    due_date: Date
    kind: ReminderKind
    message: str
    status: ReminderStatus
    species: str = Field(description="additive")
    rule: str = Field(description="additive: the rule in config/reminders.json that made it")
    source_visit_id: str | None = Field(default=None, description="additive: the visit that triggered it, if any")
    created_at: Timestamp
    updated_at: Timestamp


class ReminderUpdate(Strict):
    status: ReminderStatus
