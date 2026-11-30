from __future__ import annotations

import asyncio
import logging
import math
import secrets
import threading
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlmodel import Session, col, delete, select

from ..contracts import PlanRequest, Visit, iso_utc_ms
from ..db import PatchRow, PropertyRow, VisitRow, utcnow
from ..errors import APIError, not_found
from ..repository import patch_from_row, upsert_patch_row, upsert_visit_row
from ..services import Services
from .auth import AttemptLimiter, Viewer
from .hub import LiveHub, ProgressPump
from .models import (
    LocationPingRow,
    VolunteerRow,
    WorkdayMessageRow,
    WorkdayParticipantRow,
    WorkdayRow,
    WorkdayTaskRow,
)
from .reminders import ReminderService
from .schemas import (
    START_TIME,
    LocationPing,
    MessageIn,
    SharingIn,
    TaskUpdate,
    VolunteerIn,
    WorkdayCreate,
    WorkdayReplan,
)

log = logging.getLogger(__name__)

LEXINGTON = ZoneInfo("America/New_York")
PALETTE = ("#2563A8", "#6D4BC4", "#0E7C8C", "#B0377E", "#4A5568", "#3B4CCA")

OPEN_FOR_MESSAGES = ("published", "live")
MAX_PINGS_PER_BATCH = 500
PING_PAST_S = 10 * 60
PING_FUTURE_S = 2 * 60
DISTANCE_MAX_ACCURACY_M = 50.0
DISTANCE_MIN_STEP_M = 5.0
WALK_MAX_SPEED_MPS = 3.5
PURGE_AFTER = timedelta(hours=24)
SWEEP_EVERY_S = 600.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _ts(value: datetime | None) -> str | None:
    value = _aware(value)
    return iso_utc_ms(value) if value is not None else None


def local_start(start_time: str, day: date) -> str:
    match = START_TIME.match(start_time.strip())
    if match is None:
        raise APIError(422, "invalid_request", f"start_time {start_time!r} is not HH:MM")
    hour, minute = int(match["h"]), int(match["m"])
    if match["tz"]:
        tz = match["tz"]
        sign = -1 if tz.startswith("-") else 1
        offset = timedelta(0) if tz == "Z" else sign * timedelta(hours=int(tz[1:3]), minutes=int(tz[4:6]))
        moment = datetime.combine(day, time(hour, minute), tzinfo=timezone(offset)).astimezone(LEXINGTON)
        hour, minute = moment.hour, moment.minute
    return f"{hour:02d}:{minute:02d}"


def starts_at(row: WorkdayRow) -> datetime:
    hour, minute = (int(part) for part in row.start_time.split(":")[:2])
    return datetime.combine(date.fromisoformat(row.date), time(hour, minute), tzinfo=LEXINGTON)


def ends_at(row: WorkdayRow) -> datetime:
    return starts_at(row) + timedelta(minutes=row.minutes_available)


def start_time_out(row: WorkdayRow) -> str:
    moment = starts_at(row)
    offset = moment.strftime("%z")
    return f"{moment:%H:%M:%S}{offset[:3]}:{offset[3:]}"


def new_workday_id(day: date) -> str:
    return f"wd-{day:%Y%m%d}-{secrets.token_hex(3)}"


def volunteer_json(row: VolunteerRow) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "role": row.role, "skills": list(row.skills or []), "color": row.color,
            "active": row.active}


def task_json(row: WorkdayTaskRow) -> dict[str, Any]:
    return {"workday_id": row.workday_id, "patch_id": row.patch_id, "volunteer_id": row.volunteer_id,
            "status": row.status, "updated_at": _ts(row.updated_at), "visit_id": row.visit_id, "note": row.note,
            "seq": row.seq, "started_at": _ts(row.started_at), "done_at": _ts(row.done_at),
            "group_id": row.group_id or row.volunteer_id}


def message_json(row: WorkdayMessageRow) -> dict[str, Any]:
    return {"id": row.id, "workday_id": row.workday_id, "from_id": row.from_id, "to_id": row.to_id,
            "kind": row.kind, "body": row.body, "photo_id": row.photo_id, "lat": row.lat, "lon": row.lon,
            "at": _ts(row.at), "read_by": list(row.read_by or []),
            "photo_url": f"photos/{row.photo_id}.jpg" if row.photo_id else None}


def ping_json(workday_id: str, volunteer_id: str, lat: float, lon: float, accuracy_m: float,
              heading_deg: float | None, at: datetime) -> dict[str, Any]:
    return {"workday_id": workday_id, "volunteer_id": volunteer_id, "lat": lat, "lon": lon,
            "accuracy_m": accuracy_m, "heading_deg": heading_deg, "at": _ts(at)}


def route_group(route: dict[str, Any]) -> tuple[str, list[str]]:
    if "group_id" in route:
        return route["group_id"], [m["volunteer_id"] for m in route.get("members", [])]
    return route["volunteer_id"], [route["volunteer_id"]]


def plan_groups(plan: dict[str, Any] | None) -> dict[str, list[str]]:
    return dict(route_group(route) for route in (plan or {}).get("routes", []))


def group_of(plan: dict[str, Any] | None, volunteer_id: str) -> str | None:
    return next((gid for gid, members in plan_groups(plan).items() if volunteer_id in members), None)


def plan_stops(plan: dict[str, Any] | None) -> dict[str, tuple[str, int, dict[str, Any]]]:
    out: dict[str, tuple[str, int, dict[str, Any]]] = {}
    for route in (plan or {}).get("routes", []):
        group_id, _ = route_group(route)
        for seq, stop in enumerate(route.get("stops", []), start=1):
            out[stop["patch_id"]] = (group_id, seq, stop)
    return out


def _participants_of(row: WorkdayRow) -> list[str]:
    ids = list(row.volunteer_ids or [])
    return ids if row.leader_id in ids else [*ids, row.leader_id]


def _ensure(condition: bool, status: int, error: str, message: str) -> None:
    if not condition:
        raise APIError(status, error, message)


class LiveService:
    def __init__(self, services: Services, hub: LiveHub, reminders: ReminderService):
        self.services = services
        self.engine = services.engine
        self.hub = hub
        self.reminders = reminders
        self.pump = ProgressPump(hub, self.publish_progress)
        self.attempts = AttemptLimiter()
        self.plan_fn: Callable[[PlanRequest], Awaitable[dict[str, Any]]] = self._plan
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()
        self._stop = threading.Event()
        self._sweeper: threading.Thread | None = None

    def lock(self, workday_id: str) -> threading.RLock:
        with self._locks_guard:
            return self._locks.setdefault(workday_id, threading.RLock())

    def start_sweeper(self) -> None:
        def run() -> None:
            while not self._stop.is_set():
                try:
                    report = self.sweep()
                    if report["auto_ended"] or report["stray_pings_deleted"]:
                        log.info("Privacy sweep: %s", report)
                except Exception:
                    log.exception("Privacy sweep failed")
                self._stop.wait(SWEEP_EVERY_S)

        self._sweeper = threading.Thread(target=run, name="live-sweeper", daemon=True)
        self._sweeper.start()

    async def aclose(self) -> None:
        self._stop.set()
        self.hub.close()
        await self.pump.aclose()

    def list_volunteers(self) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            rows = s.exec(select(VolunteerRow).order_by(col(VolunteerRow.created_at), col(VolunteerRow.id))).all()
            return [volunteer_json(r) for r in rows]

    def get_volunteer(self, volunteer_id: str) -> dict[str, Any]:
        with Session(self.engine) as s:
            row = s.get(VolunteerRow, volunteer_id)
            if row is None:
                raise not_found("volunteer", volunteer_id)
            return volunteer_json(row)

    def put_volunteer(self, volunteer_id: str, body: VolunteerIn) -> tuple[dict[str, Any], bool]:
        if body.id is not None and body.id != volunteer_id:
            raise APIError(422, "invalid_request", f"body id {body.id!r} does not match the URL id {volunteer_id!r}")
        with Session(self.engine) as s:
            row = s.get(VolunteerRow, volunteer_id)
            created = row is None
            if row is None:
                count = len(s.exec(select(VolunteerRow.id)).all())
                row = VolunteerRow(id=volunteer_id, name=body.name, color=body.color or PALETTE[count % len(PALETTE)],
                                   skills=[])
            row.name, row.role, row.skills, row.active = body.name, body.role, list(body.skills), body.active
            if body.color:
                row.color = body.color
            row.updated_at = utcnow()
            s.add(row)
            s.commit()
            s.refresh(row)
            return volunteer_json(row), created

    async def _plan(self, request: PlanRequest) -> dict[str, Any]:
        patches = await asyncio.to_thread(self.services.patches_by_property, request.property_ids)
        response = await self.services.planning.plan(request, patches)
        return response.model_dump(mode="json")

    def _crew(self, s: Session, leader_id: str, volunteer_ids: list[str]) -> dict[str, VolunteerRow]:
        ids = list(dict.fromkeys([leader_id, *volunteer_ids]))
        rows = {r.id: r for r in s.exec(select(VolunteerRow).where(col(VolunteerRow.id).in_(ids))).all()}
        problems = [f"{vid}: not on the roster" for vid in ids if vid not in rows]
        problems += [f"{vid}: inactive" for vid in ids if vid in rows and not rows[vid].active]
        if problems:
            raise APIError(422, "invalid_crew", "Every crew member and the leader must be active on the roster",
                           problems)
        return rows

    def _check_properties(self, s: Session, property_ids: list[str]) -> dict[str, str]:
        rows = s.exec(select(PropertyRow).where(col(PropertyRow.id).in_(property_ids))).all()
        names = {r.id: r.name for r in rows}
        missing = [pid for pid in property_ids if pid not in names]
        if missing:
            raise APIError(404, "not_found", "Unknown property ids", [f"no property {pid!r}" for pid in missing])
        return names

    @staticmethod
    def _title(day: date, property_ids: list[str], names: dict[str, str]) -> str:
        where = [names[pid] for pid in property_ids]
        place = where[0] if len(where) == 1 else " and ".join(where) if len(where) == 2 else f"{len(where)} properties"
        return f"{day:%A} at {place}"

    @staticmethod
    def _plan_request(property_ids: list[str], day: date, crew: dict[str, VolunteerRow], volunteer_ids: list[str],
                      minutes: int) -> PlanRequest:
        return PlanRequest.model_validate({
            "property_ids": property_ids, "date": day.isoformat(), "minutes_available": minutes,
            "objective": "prevented_spread",
            "volunteers": [{"id": vid, "name": crew[vid].name, "skills": list(crew[vid].skills or [])}
                           for vid in volunteer_ids],
        })

    async def create_workday(self, body: WorkdayCreate, demo: bool) -> dict[str, Any]:
        start = local_start(body.start_time, body.date)

        def prepare() -> tuple[dict[str, VolunteerRow], str]:
            with Session(self.engine) as s:
                crew = self._crew(s, body.leader_id, body.volunteer_ids)
                names = self._check_properties(s, body.property_ids)
            return crew, body.title or self._title(body.date, body.property_ids, names)

        crew, title = await asyncio.to_thread(prepare)
        request = self._plan_request(body.property_ids, body.date, crew, body.volunteer_ids, body.minutes_available)
        plan = await self.plan_fn(request)
        workday_id = new_workday_id(body.date)

        def insert() -> None:
            with Session(self.engine) as s:
                s.add(WorkdayRow(id=workday_id, title=title, date=body.date.isoformat(), start_time=start,
                                 property_ids=list(body.property_ids), leader_id=body.leader_id,
                                 volunteer_ids=list(body.volunteer_ids), minutes_available=body.minutes_available,
                                 status="draft", plan=plan,
                                 plan_request=request.model_dump(mode="json", exclude_none=True), demo=demo))
                s.commit()

        await asyncio.to_thread(insert)
        log.info("Workday %s planned: %s, %d volunteers, %d stops", workday_id, title, len(body.volunteer_ids),
                 len(plan_stops(plan)))
        return await asyncio.to_thread(self.detail, workday_id, Viewer(coordinator=True))

    async def replan(self, workday_id: str, body: WorkdayReplan, demo: bool) -> dict[str, Any]:
        def prepare() -> tuple[WorkdayRow, dict[str, VolunteerRow], str]:
            with Session(self.engine) as s:
                row = self._get(s, workday_id)
                _ensure(row.status in ("draft", "published"), 409, "replan_not_allowed",
                        f"A {row.status} workday can't be replanned; plan a new one")
                day = body.date or date.fromisoformat(row.date)
                property_ids = body.property_ids or list(row.property_ids)
                volunteer_ids = body.volunteer_ids or list(row.volunteer_ids)
                crew = self._crew(s, body.leader_id or row.leader_id, volunteer_ids)
                names = self._check_properties(s, property_ids)
                if body.title:
                    title = body.title
                elif body.date or body.property_ids:
                    title = self._title(day, property_ids, names)
                else:
                    title = row.title
                s.expunge(row)
            return row, crew, title

        row, crew, title = await asyncio.to_thread(prepare)
        day = body.date or date.fromisoformat(row.date)
        property_ids = body.property_ids or list(row.property_ids)
        volunteer_ids = body.volunteer_ids or list(row.volunteer_ids)
        minutes = body.minutes_available or row.minutes_available
        request = self._plan_request(property_ids, day, crew, volunteer_ids, minutes)
        plan = await self.plan_fn(request)

        def save() -> str:
            with self.lock(workday_id), Session(self.engine) as s:
                current = self._get(s, workday_id)
                _ensure(current.status == row.status, 409, "status_changed",
                        f"The workday became {current.status} while it was being replanned")
                current.title, current.date, current.property_ids = title, day.isoformat(), list(property_ids)
                current.start_time = local_start(body.start_time, day) if body.start_time else current.start_time
                current.leader_id = body.leader_id or current.leader_id
                current.volunteer_ids, current.minutes_available = list(volunteer_ids), minutes
                current.plan, current.plan_request = plan, request.model_dump(mode="json", exclude_none=True)
                current.demo = current.demo or demo
                if current.status == "published":
                    self._sync_tasks(s, current)
                s.add(current)
                s.commit()
                return current.status

        status = await asyncio.to_thread(save)
        if status == "published":
            await asyncio.to_thread(self._publish_workday, workday_id)
            self.pump.poke(workday_id)
        return await asyncio.to_thread(self.detail, workday_id, Viewer(coordinator=True))

    def _get(self, s: Session, workday_id: str) -> WorkdayRow:
        row = s.get(WorkdayRow, workday_id)
        if row is None:
            raise not_found("workday", workday_id)
        return row

    def find_by_code(self, code: str) -> WorkdayRow | None:
        with Session(self.engine) as s:
            row = s.exec(select(WorkdayRow).where(WorkdayRow.join_code == code.strip(),
                                                  col(WorkdayRow.status).in_(["published", "live"]))).first()
            if row is not None:
                s.expunge(row)
            return row

    def join_code(self, workday_id: str) -> str | None:
        with Session(self.engine) as s:
            row = self._get(s, workday_id)
            return row.join_code if row.status != "draft" else None

    def _patch_points(self, s: Session, patch_ids: Iterable[str]) -> list[dict[str, Any]]:
        ids = list(dict.fromkeys(patch_ids))
        rows = {r.id: r for r in s.exec(select(PatchRow).where(col(PatchRow.id).in_(ids))).all()} if ids else {}
        return [{"id": r.id, "property_id": r.property_id, "species": r.species, "status": r.status,
                 "lon": round(r.lon, 7), "lat": round(r.lat, 7), "area_m2": (r.document or {}).get("area_m2")}
                for pid in ids if (r := rows.get(pid)) is not None]

    def _crew_json(self, s: Session, row: WorkdayRow) -> list[dict[str, Any]]:
        ids = _participants_of(row)
        people = {r.id: r for r in s.exec(select(VolunteerRow).where(col(VolunteerRow.id).in_(ids))).all()}
        parts = {p.volunteer_id: p for p in s.exec(select(WorkdayParticipantRow)
                                                   .where(WorkdayParticipantRow.workday_id == row.id)).all()}
        out = []
        for vid in ids:
            person, part = people.get(vid), parts.get(vid)
            out.append({"id": vid, "name": person.name if person else vid,
                        "role": person.role if person else "steward",
                        "color": person.color if person else PALETTE[len(out) % len(PALETTE)],
                        "skills": list(person.skills or []) if person else [],
                        "sharing": bool(part and part.sharing),
                        "assignment_seen_at": _ts(part.assignment_seen_at) if part else None})
        return out

    def _tasks(self, s: Session, row: WorkdayRow) -> list[WorkdayTaskRow]:
        order = {gid: i for i, gid in enumerate(plan_groups(row.plan))}
        tasks = s.exec(select(WorkdayTaskRow).where(WorkdayTaskRow.workday_id == row.id)).all()
        return sorted(tasks, key=lambda t: (order.get(t.group_id or t.volunteer_id, len(order)), t.seq))

    def _assignment(self, s: Session, row: WorkdayRow, volunteer_id: str,
                    tasks: list[WorkdayTaskRow]) -> dict[str, Any]:
        group_id = group_of(row.plan, volunteer_id)
        route = next((r for r in (row.plan or {}).get("routes", []) if route_group(r)[0] == group_id), None)
        ours = [t for t in tasks if group_id is not None and (t.group_id or t.volunteer_id) == group_id]
        stops = [stop["patch_id"] for stop in (route or {}).get("stops", [])]
        return {"volunteer_id": volunteer_id, "group_id": group_id,
                "route": route if route and route.get("stops") else None,
                "tasks": [task_json(t) for t in ours], "patches": self._patch_points(s, stops)}

    def _workday_json(self, s: Session, row: WorkdayRow, privileged: bool, volunteer_id: str | None,
                      tasks: list[WorkdayTaskRow] | None = None) -> dict[str, Any]:
        tasks = self._tasks(s, row) if tasks is None else tasks
        return {
            "id": row.id, "title": row.title, "date": row.date, "start_time": start_time_out(row),
            "property_ids": list(row.property_ids), "leader_id": row.leader_id,
            "volunteer_ids": list(row.volunteer_ids), "minutes_available": row.minutes_available,
            "status": row.status, "plan": row.plan if privileged else None,
            "join_code": row.join_code if privileged else None, "created_at": _ts(row.created_at),
            "published_at": _ts(row.published_at), "started_at": _ts(row.started_at), "ended_at": _ts(row.ended_at),
            "starts_at": iso_utc_ms(starts_at(row)), "ends_at": iso_utc_ms(ends_at(row)),
            "volunteers": self._crew_json(s, row),
            "assignment": (self._assignment(s, row, volunteer_id, tasks)
                           if volunteer_id and volunteer_id in _participants_of(row) else None),
            "demo": row.demo,
        }

    def _nodes(self, row: WorkdayRow) -> dict[str, tuple[float, float]]:
        trails = self.services.trails
        out: dict[str, tuple[float, float]] = {}
        if trails is None:
            return out
        for route in (row.plan or {}).get("routes", []):
            for node_id in (route.get("start_node"), route.get("end_node"),
                            *(stop.get("node_id") for stop in route.get("stops", []))):
                node = trails.nodes.get(node_id) if node_id else None
                if node is not None:
                    out[node.id] = (round(node.lon, 7), round(node.lat, 7))
        return out

    def _mark_seen(self, s: Session, workday_id: str, volunteer_id: str) -> None:
        part = s.get(WorkdayParticipantRow, (workday_id, volunteer_id))
        if part is not None:
            part.assignment_seen_at = utcnow()
            s.add(part)
            s.commit()

    def detail(self, workday_id: str, viewer: Viewer, volunteer_id: str | None = None,
               record_seen: bool = True) -> dict[str, Any]:
        with Session(self.engine) as s:
            row = self._get(s, workday_id)
            if not viewer.coordinator and row.status == "draft":
                raise not_found("workday", workday_id)
            if record_seen and volunteer_id and not viewer.coordinator:
                self._mark_seen(s, workday_id, volunteer_id)
            tasks = self._tasks(s, row)
            body = self._workday_json(s, row, True, volunteer_id, tasks)
            stops = plan_stops(row.plan)
            body.update({
                "tasks": [task_json(t) for t in tasks],
                "patches": self._patch_points(s, stops),
                "nodes": self._nodes(row),
                "summary": row.summary,
                "ended_by": row.ended_by,
            })
            return body

    def workday_json(self, workday_id: str, volunteer_id: str | None = None) -> dict[str, Any]:
        with Session(self.engine) as s:
            if volunteer_id:
                self._mark_seen(s, workday_id, volunteer_id)
            return self._workday_json(s, self._get(s, workday_id), True, volunteer_id)

    def list_workdays(self, viewer: Viewer, volunteer_id: str | None, statuses: list[str] | None) -> list[dict]:
        with Session(self.engine) as s:
            statement = select(WorkdayRow)
            if statuses:
                statement = statement.where(col(WorkdayRow.status).in_(statuses))
            if not viewer.coordinator:
                statement = statement.where(WorkdayRow.status != "draft")
            rows = s.exec(statement.order_by(col(WorkdayRow.date), col(WorkdayRow.start_time),
                                             col(WorkdayRow.created_at))).all()
            if volunteer_id:
                rows = [r for r in rows if volunteer_id in _participants_of(r)]
                if not viewer.coordinator:
                    for r in rows:
                        self._mark_seen(s, r.id, volunteer_id)
            return [self._workday_json(s, r, viewer.coordinator, volunteer_id) for r in rows]

    def _new_code(self, s: Session) -> str:
        taken = set(s.exec(select(WorkdayRow.join_code).where(col(WorkdayRow.status).in_(["published", "live"]))))
        while True:
            code = f"{secrets.randbelow(900_000) + 100_000}"
            if code not in taken:
                return code

    def _sync_tasks(self, s: Session, row: WorkdayRow) -> None:
        s.exec(delete(WorkdayTaskRow).where(col(WorkdayTaskRow.workday_id) == row.id))
        now = utcnow()
        members = plan_groups(row.plan)
        for patch_id, (group_id, seq, _) in plan_stops(row.plan).items():
            s.add(WorkdayTaskRow(workday_id=row.id, patch_id=patch_id, volunteer_id=members[group_id][0],
                                 group_id=group_id, seq=seq, status="pending", updated_at=now))
        wanted = set(_participants_of(row))
        for part in s.exec(select(WorkdayParticipantRow).where(WorkdayParticipantRow.workday_id == row.id)).all():
            if part.volunteer_id not in wanted:
                s.delete(part)
            wanted.discard(part.volunteer_id)
        for vid in wanted:
            s.add(WorkdayParticipantRow(workday_id=row.id, volunteer_id=vid))

    def publish(self, workday_id: str, demo: bool) -> dict[str, Any]:
        with self.lock(workday_id), Session(self.engine) as s:
            row = self._get(s, workday_id)
            changed = row.status == "draft"
            if changed:
                _ensure(row.plan is not None, 409, "no_plan", "This workday has no plan to publish")
                row.join_code = row.join_code or self._new_code(s)
                row.status, row.published_at = "published", utcnow()
                row.demo = row.demo or demo
                self._sync_tasks(s, row)
                s.add(row)
                s.commit()
            else:
                _ensure(row.status == "published", 409, f"already_{row.status}", f"The workday is already {row.status}")
        if changed:
            self._publish_workday(workday_id)
            self.pump.poke(workday_id)
            log.info("Workday %s published, join code issued", workday_id)
        return self.detail(workday_id, Viewer(coordinator=True))

    def start(self, workday_id: str, demo: bool) -> dict[str, Any]:
        with self.lock(workday_id), Session(self.engine) as s:
            row = self._get(s, workday_id)
            changed = row.status == "published"
            if changed:
                row.status, row.started_at = "live", utcnow()
                row.demo = row.demo or demo
                s.add(row)
                s.commit()
            else:
                _ensure(row.status == "live", 409, "not_published",
                        f"Only a published workday can start (this one is {row.status})")
        if changed:
            self._publish_workday(workday_id)
            self.pump.poke(workday_id)
        return self.detail(workday_id, Viewer(coordinator=True))

    def end(self, workday_id: str, demo: bool, by: str = "leader", now: datetime | None = None) -> dict[str, Any]:
        now = now or utcnow()
        with self.lock(workday_id):
            with Session(self.engine) as s:
                row = self._get(s, workday_id)
                if row.status == "done":
                    changed = False
                else:
                    _ensure(row.status in ("published", "live"), 409, "not_started",
                            f"A {row.status} workday has nothing to end")
                    changed = True
            if changed:
                summary = self._summary(workday_id, now)
                with Session(self.engine) as s:
                    row = self._get(s, workday_id)
                    deleted = self._purge_locations(s, workday_id)
                    row.status, row.ended_at, row.ended_by = "done", now, by
                    row.summary = {**summary, "pings_deleted": deleted}
                    row.demo = row.demo or demo
                    s.add(row)
                    s.commit()
                log.info("Workday %s ended (%s): %d pings deleted, aggregates kept", workday_id, by, deleted)
        if changed:
            self.hub.forget(workday_id)
            self._publish_workday(workday_id)
            self.publish_progress(workday_id)
        return self.detail(workday_id, Viewer(coordinator=True))

    def _purge_locations(self, s: Session, workday_id: str, volunteer_id: str | None = None) -> int:
        statement = delete(LocationPingRow).where(col(LocationPingRow.workday_id) == workday_id)
        if volunteer_id is not None:
            statement = statement.where(col(LocationPingRow.volunteer_id) == volunteer_id)
        deleted = s.exec(statement).rowcount or 0
        parts = s.exec(select(WorkdayParticipantRow).where(WorkdayParticipantRow.workday_id == workday_id)).all()
        for part in parts:
            if volunteer_id is not None and part.volunteer_id != volunteer_id:
                continue
            part.last_lat = part.last_lon = part.last_accuracy_m = part.last_heading_deg = None
            part.anchor_lat = part.anchor_lon = part.anchor_accuracy_m = None
            part.anchor_at = None
            if volunteer_id is None:
                part.sharing = False
            s.add(part)
        return deleted

    def _participant(self, s: Session, workday_id: str, volunteer_id: str) -> WorkdayParticipantRow:
        part = s.get(WorkdayParticipantRow, (workday_id, volunteer_id))
        if part is None:
            raise APIError(403, "not_a_participant", f"{volunteer_id!r} is not on this workday's crew")
        return part

    def update_task(self, workday_id: str, patch_id: str, body: TaskUpdate, viewer: Viewer,
                    demo: bool) -> dict[str, Any]:
        with self.lock(workday_id), Session(self.engine) as s:
            row = self._get(s, workday_id)
            _ensure(row.status == "live", 409, "workday_not_live",
                    f"Tasks are checked off while the workday is live (it is {row.status})")
            task = s.get(WorkdayTaskRow, (workday_id, patch_id))
            if task is None:
                raise not_found("task", f"{workday_id}/{patch_id}")
            actor = body.volunteer_id or task.volunteer_id
            group = plan_groups(row.plan).get(task.group_id or task.volunteer_id, [task.volunteer_id])
            if not viewer.coordinator and actor not in group:
                raise APIError(403, "not_assigned",
                               f"{patch_id} is the task of {', '.join(group)}'s group, not of {actor}")
            now = utcnow()
            before = task.status
            task.status, task.updated_at, task.updated_by, task.demo = body.status, now, actor, demo
            if body.note is not None:
                task.note = body.note
            if body.status == "in_progress" and task.started_at is None:
                task.started_at = now
            if body.status == "done":
                task.done_at = now
            elif before == "done":
                task.done_at = None
            if body.visit_id is not None:
                task.visit_id = body.visit_id
            if not demo:
                if body.status == "done" and before != "done" and body.visit_id is None:
                    self._record_visit(s, row, task, body.action)
                elif before == "done" and body.status != "done":
                    self._undo_visit(s, task)
            part = s.get(WorkdayParticipantRow, (workday_id, actor))
            if part is not None:
                part.last_seen_at, part.demo = now, demo
                s.add(part)
            if demo and not row.demo:
                row.demo = True
                s.add(row)
            s.add(task)
            s.commit()
            s.refresh(task)
            payload = task_json(task)
        self.hub.publish(workday_id, "task", {**payload, "demo": demo})
        self.pump.poke(workday_id)
        return payload

    def _task_action(self, row: WorkdayRow, patch_id: str) -> str:
        task = next((t for t in (row.plan or {}).get("tasks", []) if t.get("patch_id") == patch_id), None)
        return "treated" if task and task.get("required_skill") == "herbicide_licensed" else "removed"

    def _effort_min(self, task: WorkdayTaskRow, stop: dict[str, Any] | None) -> int:
        stop = stop or {}
        workers = int(stop.get("workers", 1))
        planned = float(stop.get("effort_person_min", workers * float(stop.get("work_min", 0))))
        start, end = _aware(task.started_at), _aware(task.done_at)
        if task.demo or start is None or end is None:
            return max(round(planned), 1)
        measured = workers * (end - start).total_seconds() / 60
        return max(1, round(min(measured, 4 * planned) if planned else measured))

    @staticmethod
    def _visit_id(workday_id: str, patch_id: str) -> str:
        return f"visit-{workday_id}-{patch_id}"[:128]

    def _record_visit(self, s: Session, row: WorkdayRow, task: WorkdayTaskRow, action: str | None) -> None:
        stop = plan_stops(row.plan).get(task.patch_id, (None, 0, None))[2] or {}
        action = action or self._task_action(row, task.patch_id)
        note = task.note or f"{row.title}: workday task"
        patch_ids = list(stop.get("patch_ids") or [task.patch_id])
        effort = self._effort_min(task, stop)
        share = max(1, effort // len(patch_ids))
        before: dict[str, str] = {}
        for i, patch_id in enumerate(patch_ids):
            visit_id = self._visit_id(row.id, patch_id)
            minutes = max(1, effort - share * (len(patch_ids) - 1)) if i == 0 else share
            visit = Visit.model_validate({"id": visit_id, "patch_id": patch_id, "at": task.done_at or utcnow(),
                                          "action": action, "effort_person_min": minutes, "photo_ids": [],
                                          "notes": note})
            s.add(upsert_visit_row(s.get(VisitRow, visit_id), visit))
            patch_row = s.get(PatchRow, patch_id)
            if patch_row is not None:
                patch = patch_from_row(patch_row)
                before[patch_id] = patch.status
                patch.status = "treated" if action == "treated" else "cleared"
                s.add(upsert_patch_row(patch_row, patch, origin=patch_row.origin))
        task.patch_status_before = before.get(task.patch_id)
        task.statuses_before = before if len(patch_ids) > 1 else None
        task.visit_id, task.visit_recorded = self._visit_id(row.id, task.patch_id), True

    def _undo_visit(self, s: Session, task: WorkdayTaskRow) -> None:
        if not task.visit_recorded:
            return
        before = dict(task.statuses_before or {})
        if not before and task.patch_status_before:
            before = {task.patch_id: task.patch_status_before}
        for patch_id in before or [task.patch_id]:
            visit_id = task.visit_id if patch_id == task.patch_id else self._visit_id(task.workday_id, patch_id)
            if visit_id and (visit := s.get(VisitRow, visit_id)) is not None:
                s.delete(visit)
            patch_row = s.get(PatchRow, patch_id)
            if patch_row is not None and before.get(patch_id):
                patch = patch_from_row(patch_row)
                patch.status = before[patch_id]
                s.add(upsert_patch_row(patch_row, patch, origin=patch_row.origin))
        task.visit_id, task.visit_recorded = None, False
        task.patch_status_before, task.statuses_before = None, None

    def set_sharing(self, workday_id: str, body: SharingIn, demo: bool) -> dict[str, Any]:
        with self.lock(workday_id), Session(self.engine) as s:
            row = self._get(s, workday_id)
            _ensure(row.status in ("published", "live"), 409, "workday_closed",
                    f"Location sharing is for published and live workdays (this one is {row.status})")
            part = self._participant(s, workday_id, body.volunteer_id)
            now = utcnow()
            if not body.sharing:
                self._purge_locations(s, workday_id, body.volunteer_id)
                part = self._participant(s, workday_id, body.volunteer_id)
            part.sharing, part.sharing_changed_at, part.demo = body.sharing, now, demo
            s.add(part)
            if demo and not row.demo:
                row.demo = True
                s.add(row)
            s.commit()
        self.pump.poke(workday_id)
        return {"workday_id": workday_id, "volunteer_id": body.volunteer_id, "sharing": body.sharing,
                "changed_at": iso_utc_ms(now)}

    def _track(self, part: WorkdayParticipantRow, ping: LocationPing, at: datetime, demo: bool) -> None:
        last = _aware(part.last_ping_at)
        part.ping_count += 1
        part.first_ping_at = min(filter(None, [_aware(part.first_ping_at), at]))
        if last is not None and at < last:
            return
        part.last_ping_at = at
        part.last_lat, part.last_lon = ping.lat, ping.lon
        part.last_accuracy_m, part.last_heading_deg = ping.accuracy_m, ping.heading_deg
        part.last_seen_at = max(filter(None, [_aware(part.last_seen_at), at]))
        part.demo = demo
        if ping.accuracy_m > DISTANCE_MAX_ACCURACY_M:
            return
        if part.anchor_lat is None or part.anchor_lon is None:
            part.anchor_lat, part.anchor_lon, part.anchor_accuracy_m, part.anchor_at = (
                ping.lat, ping.lon, ping.accuracy_m, at)
            return
        step = haversine_m(part.anchor_lat, part.anchor_lon, ping.lat, ping.lon)
        if step < max(DISTANCE_MIN_STEP_M, 0.5 * ((part.anchor_accuracy_m or 0) + ping.accuracy_m)):
            return
        anchor_at = _aware(part.anchor_at)
        seconds = (at - anchor_at).total_seconds() if anchor_at else 0
        if demo or seconds <= 0 or step / seconds <= WALK_MAX_SPEED_MPS:
            part.walk_m += step
        part.anchor_lat, part.anchor_lon, part.anchor_accuracy_m, part.anchor_at = (
            ping.lat, ping.lon, ping.accuracy_m, at)

    def ingest_locations(self, workday_id: str, pings: list[LocationPing], demo: bool) -> dict[str, Any]:
        if len(pings) > MAX_PINGS_PER_BATCH:
            raise APIError(413, "too_large", f"Send at most {MAX_PINGS_PER_BATCH} pings per batch")
        wrong = [i for i, p in enumerate(pings) if p.workday_id != workday_id]
        if wrong:
            raise APIError(422, "invalid_request", "Every ping must name this workday",
                           [f"[{i}].workday_id is {pings[i].workday_id!r}" for i in wrong])
        accepted: list[tuple[LocationPing, datetime]] = []
        with self.lock(workday_id), Session(self.engine) as s:
            row = self._get(s, workday_id)
            _ensure(row.status == "live", 409, "workday_not_live",
                    f"Locations are accepted only while the workday is live (it is {row.status})")
            parts = {}
            for vid in dict.fromkeys(p.volunteer_id for p in pings):
                part = self._participant(s, workday_id, vid)
                if not part.sharing:
                    raise APIError(403, "location_sharing_off",
                                   f"{vid} has not opted in to sharing their location for this workday")
                parts[vid] = part
            now = utcnow()
            earliest = (_aware(row.started_at) or now) - timedelta(seconds=PING_PAST_S)
            latest = now + timedelta(seconds=PING_FUTURE_S)
            for ping in sorted(pings, key=lambda p: p.at):
                at = ping.at.astimezone(UTC)
                if not earliest <= at <= latest:
                    continue
                s.add(LocationPingRow(workday_id=workday_id, volunteer_id=ping.volunteer_id, lat=ping.lat,
                                      lon=ping.lon, accuracy_m=ping.accuracy_m, heading_deg=ping.heading_deg, at=at,
                                      received_at=now, demo=demo))
                self._track(parts[ping.volunteer_id], ping, at, demo)
                accepted.append((ping, at))
            for part in parts.values():
                s.add(part)
            if demo and not row.demo:
                row.demo = True
                s.add(row)
            s.commit()
        for ping, at in accepted:
            self.hub.publish(workday_id, "location",
                             {**ping_json(workday_id, ping.volunteer_id, ping.lat, ping.lon, ping.accuracy_m,
                                          ping.heading_deg, at), "demo": demo},
                             public=None, buffer=False)
        if accepted:
            self.pump.poke(workday_id)
        return {"workday_id": workday_id, "accepted": len(accepted), "dropped": len(pings) - len(accepted)}

    @staticmethod
    def _audience(row: WorkdayRow, message: WorkdayMessageRow) -> frozenset[str] | None:
        if message.to_id is None:
            return None if message.from_id == row.leader_id else frozenset({message.from_id, row.leader_id})
        return frozenset({message.from_id, message.to_id})

    def _may_read(self, row: WorkdayRow, message: WorkdayMessageRow, viewer: Viewer) -> bool:
        if viewer.coordinator:
            return True
        audience = self._audience(row, message)
        return audience is None or viewer.volunteer_id in audience

    def post_message(self, workday_id: str, body: MessageIn, demo: bool) -> tuple[dict[str, Any], bool]:
        with self.lock(workday_id), Session(self.engine) as s:
            row = self._get(s, workday_id)
            if body.id is not None and (existing := s.get(WorkdayMessageRow, body.id)) is not None:
                _ensure(existing.workday_id == workday_id, 409, "id_taken", f"Message id {body.id!r} is taken")
                return message_json(existing), False
            _ensure(row.status in OPEN_FOR_MESSAGES, 409, "workday_closed",
                    f"Messages are for published and live workdays (this one is {row.status})")
            crew = set(_participants_of(row))
            problems = [f"{field} {vid!r} is not on this workday" for field, vid in
                        (("from_id", body.from_id), ("to_id", body.to_id)) if vid is not None and vid not in crew]
            if problems:
                raise APIError(403, "not_a_participant", problems[0], problems)
            now = utcnow()
            at = min(body.at.astimezone(UTC), now) if body.at is not None else now
            at = at.replace(microsecond=at.microsecond // 1000 * 1000)
            message = WorkdayMessageRow(id=body.id or f"msg-{secrets.token_hex(6)}", workday_id=workday_id,
                                        from_id=body.from_id, to_id=body.to_id, kind=body.kind, body=body.body.strip(),
                                        photo_id=body.photo_id, lat=body.lat, lon=body.lon, at=at, received_at=now,
                                        read_by=[body.from_id], demo=demo)
            s.add(message)
            part = s.get(WorkdayParticipantRow, (workday_id, body.from_id))
            if part is not None:
                part.last_seen_at = max(filter(None, [_aware(part.last_seen_at), now]))
                s.add(part)
            if demo and not row.demo:
                row.demo = True
                s.add(row)
            s.commit()
            s.refresh(message)
            payload, audience = message_json(message), self._audience(row, message)
        self.hub.publish(workday_id, "message", {**payload, "demo": demo}, visible_to=audience)
        self.pump.poke(workday_id)
        return payload, True

    def list_messages(self, workday_id: str, viewer: Viewer, since: datetime | None) -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            row = self._get(s, workday_id)
            statement = select(WorkdayMessageRow).where(WorkdayMessageRow.workday_id == workday_id)
            if since is not None:
                statement = statement.where(col(WorkdayMessageRow.at) > since.astimezone(UTC))
            rows = s.exec(statement.order_by(col(WorkdayMessageRow.at), col(WorkdayMessageRow.id))).all()
            return [message_json(m) for m in rows if self._may_read(row, m, viewer)]

    def mark_read(self, workday_id: str, message_id: str, volunteer_id: str, viewer: Viewer) -> dict[str, Any]:
        with self.lock(workday_id), Session(self.engine) as s:
            row = self._get(s, workday_id)
            message = s.get(WorkdayMessageRow, message_id)
            if message is None or message.workday_id != workday_id:
                raise not_found("message", message_id)
            reader = Viewer(coordinator=viewer.coordinator, volunteer_id=volunteer_id)
            if volunteer_id not in _participants_of(row) or not self._may_read(row, message, reader):
                raise APIError(403, "not_a_reader", f"{volunteer_id!r} can't read this message")
            changed = volunteer_id not in (message.read_by or [])
            if changed:
                message.read_by = [*(message.read_by or []), volunteer_id]
                s.add(message)
                s.commit()
                s.refresh(message)
            payload, audience, demo = message_json(message), self._audience(row, message), message.demo
        if changed:
            self.hub.publish(workday_id, "message", {**payload, "demo": demo}, visible_to=audience)
        return payload

    def _progress_views(self, workday_id: str) -> tuple[dict[str, Any], dict[str, Any], bool]:
        with Session(self.engine) as s:
            row = self._get(s, workday_id)
            tasks = self._tasks(s, row)
            parts = {p.volunteer_id: p for p in s.exec(select(WorkdayParticipantRow)
                                                       .where(WorkdayParticipantRow.workday_id == workday_id)).all()}
            stops = plan_stops(row.plan)

        def value(t: WorkdayTaskRow) -> float:
            return float(stops[t.patch_id][2].get("value_m2", 0.0)) if t.patch_id in stops else 0.0

        done = [t for t in tasks if t.status == "done"]
        metrics = (row.plan or {}).get("metrics") or {}
        ci90 = metrics.get("ci90")
        live = row.status == "live"
        groups = plan_groups(row.plan)

        def tasks_of(group_id: str | None) -> list[WorkdayTaskRow]:
            return [t for t in tasks if group_id is not None and (t.group_id or t.volunteer_id) == group_id]

        per_group = [{"group_id": gid, "volunteer_ids": members, "done": sum(t.status == "done" for t in ours),
                      "total": len(ours), "in_progress": sum(t.status == "in_progress" for t in ours)}
                     for gid, members in groups.items() for ours in [tasks_of(gid)]]
        per_volunteer, public_per_volunteer = [], []
        for vid in _participants_of(row):
            group_id = group_of(row.plan, vid)
            mine = tasks_of(group_id)
            part = parts.get(vid)
            showing = bool(live and part and part.sharing and part.last_lat is not None)
            entry = {
                "volunteer_id": vid, "group_id": group_id,
                "done": sum(t.status == "done" for t in mine), "total": len(mine),
                "last_seen_at": _ts(part.last_seen_at) if part else None,
                "last_lat": part.last_lat if showing else None,
                "last_lon": part.last_lon if showing else None,
                "in_progress": sum(t.status == "in_progress" for t in mine),
                "sharing": bool(part and part.sharing), "walk_m": round(part.walk_m) if part else 0,
            }
            per_volunteer.append(entry)
            public_per_volunteer.append({**entry, "last_lat": None, "last_lon": None})
        leader = {
            "workday_id": workday_id, "tasks_total": len(tasks), "tasks_done": len(done),
            "tasks_in_progress": sum(t.status == "in_progress" for t in tasks),
            "person_min_worked": float(sum(self._effort_min(t, stops.get(t.patch_id, (None, 0, None))[2])
                                           for t in done)),
            "walk_m": float(round(sum(p.walk_m for p in parts.values()))),
            "prevented_m2_done": round(sum(value(t) for t in done), 1),
            "prevented_m2_planned": round(sum(value(t) for t in tasks), 1),
            "per_volunteer": per_volunteer, "per_group": per_group, "updated_at": iso_utc_ms(utcnow()),
            "tasks_skipped": sum(t.status == "skipped" for t in tasks), "prevented_m2_method": "additive",
            "prevented_m2_planned_joint": metrics.get("prevented_m2_5yr"),
            "prevented_m2_planned_joint_ci90": list(ci90) if ci90 else None, "status": row.status,
        }
        return leader, {**leader, "per_volunteer": public_per_volunteer}, row.demo

    def progress(self, workday_id: str, viewer: Viewer) -> dict[str, Any]:
        leader, public, _ = self._progress_views(workday_id)
        return leader if viewer.coordinator else public

    def publish_progress(self, workday_id: str) -> None:
        leader, public, demo = self._progress_views(workday_id)
        self.hub.publish(workday_id, "progress", {**leader, "demo": demo}, {**public, "demo": demo}, buffer=False)

    def _summary(self, workday_id: str, now: datetime) -> dict[str, Any]:
        leader, _, _ = self._progress_views(workday_id)
        with Session(self.engine) as s:
            parts = {p.volunteer_id: p for p in s.exec(select(WorkdayParticipantRow)
                                                       .where(WorkdayParticipantRow.workday_id == workday_id)).all()}
            tasks = s.exec(select(WorkdayTaskRow).where(WorkdayTaskRow.workday_id == workday_id)).all()
        per_volunteer = []
        for entry in leader["per_volunteer"]:
            vid = entry["volunteer_id"]
            part = parts.get(vid)
            group_id = entry.get("group_id")
            moments = [m for t in tasks if group_id is not None and (t.group_id or t.volunteer_id) == group_id
                       for m in (_aware(t.started_at), _aware(t.done_at)) if m]
            if part is not None:
                moments += [m for m in (_aware(part.first_ping_at), _aware(part.last_ping_at)) if m]
            first, last = (min(moments), max(moments)) if moments else (None, None)
            per_volunteer.append({
                "volunteer_id": vid, "done": entry["done"], "total": entry["total"], "walk_m": entry["walk_m"],
                "first_seen_at": _ts(first), "last_seen_at": _ts(last),
                "time_on_site_min": round((last - first).total_seconds() / 60, 1) if first and last else 0.0,
                "pings": part.ping_count if part else 0,
            })
        keep = ("tasks_total", "tasks_done", "tasks_skipped", "person_min_worked", "walk_m", "prevented_m2_done",
                "prevented_m2_planned", "prevented_m2_method", "prevented_m2_planned_joint",
                "prevented_m2_planned_joint_ci90")
        return {"ended_at": iso_utc_ms(now), **{k: leader[k] for k in keep}, "per_volunteer": per_volunteer}

    def snapshot(self, workday_id: str, viewer: Viewer) -> list[tuple[str, dict[str, Any]]]:
        events: list[tuple[str, dict[str, Any]]] = []
        detail = self.detail(workday_id, Viewer(coordinator=True), viewer.volunteer_id, record_seen=False)
        if not viewer.coordinator and viewer.volunteer_id is None:
            detail = {**detail, "assignment": None}
        events.append(("workday", detail))
        with Session(self.engine) as s:
            row = self._get(s, workday_id)
            for task in self._tasks(s, row):
                events.append(("task", {**task_json(task), "demo": task.demo}))
            messages = s.exec(select(WorkdayMessageRow).where(WorkdayMessageRow.workday_id == workday_id)
                              .order_by(col(WorkdayMessageRow.at), col(WorkdayMessageRow.id))).all()
            for message in messages:
                if self._may_read(row, message, viewer):
                    events.append(("message", {**message_json(message), "demo": message.demo}))
            if viewer.coordinator:
                events += self._latest_locations(s, row)
        leader, public, demo = self._progress_views(workday_id)
        events.append(("progress", {**(leader if viewer.coordinator else public), "demo": demo}))
        return events

    def _latest_locations(self, s: Session, row: WorkdayRow) -> list[tuple[str, dict[str, Any]]]:
        if row.status != "live":
            return []
        parts = s.exec(select(WorkdayParticipantRow).where(WorkdayParticipantRow.workday_id == row.id)).all()
        return [("location", {**ping_json(row.id, p.volunteer_id, p.last_lat, p.last_lon, p.last_accuracy_m or 0.0,
                                          p.last_heading_deg, p.last_ping_at), "demo": p.demo})
                for p in parts if p.sharing and p.last_lat is not None and p.last_lon is not None and p.last_ping_at]

    def resume_extras(self, workday_id: str, viewer: Viewer) -> list[tuple[str, dict[str, Any]]]:
        with Session(self.engine) as s:
            row = self._get(s, workday_id)
            events = self._latest_locations(s, row) if viewer.coordinator else []
        leader, public, demo = self._progress_views(workday_id)
        events.append(("progress", {**(leader if viewer.coordinator else public), "demo": demo}))
        return events

    def sweep(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or utcnow()
        with Session(self.engine) as s:
            stale = [r.id for r in s.exec(select(WorkdayRow).where(WorkdayRow.status == "live")).all()
                     if now >= ends_at(r) + PURGE_AFTER]
        for workday_id in stale:
            self.end(workday_id, demo=False, by="auto", now=now)
        with Session(self.engine) as s:
            live_ids = list(s.exec(select(WorkdayRow.id).where(WorkdayRow.status == "live")).all())
            stray = s.exec(delete(LocationPingRow).where(col(LocationPingRow.workday_id).not_in(live_ids))).rowcount
            s.commit()
        return {"auto_ended": stale, "stray_pings_deleted": stray or 0}

    def _publish_workday(self, workday_id: str) -> None:
        leader = self.detail(workday_id, Viewer(coordinator=True), record_seen=False)
        self.hub.publish(workday_id, "workday", leader, {**leader, "assignment": None})
