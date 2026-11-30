from __future__ import annotations

import json
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from ..contracts import iso_utc_ms
from ..db import PatchRow, VisitRow, utcnow
from ..errors import APIError, not_found
from .models import ReminderRow

KINDS = {"revisit_resprout", "seasonal", "fruiting"}
STALE_DAYS = 120

SPECIES_LABELS = {
    "oriental_bittersweet": "Oriental bittersweet",
    "knotweed": "knotweed",
    "burning_bush": "burning bush",
    "tree_of_heaven": "tree of heaven",
    "slf_egg_mass": "lanternfly egg mass",
    "slf_nymph": "lanternfly nymph",
    "slf_adult": "lanternfly adult",
}


def species_label(key: str) -> str:
    return SPECIES_LABELS.get(key, key.replace("_", " "))


def _month_day(value: str) -> tuple[int, int]:
    month, day = (int(part) for part in value.split("-"))
    date(2024, month, day)
    return month, day


def _on(year: int, md: tuple[int, int]) -> date:
    month, day = md
    if (month, day) == (2, 29):
        day = 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28
    return date(year, month, day)


def _next_on_or_after(start: date, md: tuple[int, int]) -> date:
    candidate = _on(start.year, md)
    return candidate if candidate >= start else _on(start.year + 1, md)


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str
    message: str
    visit_action: str | None = None
    species: frozenset[str] | None = None
    phenology: str | None = None
    no_activity_since: tuple[int, int] | None = None
    season: tuple[tuple[int, int], tuple[int, int]] | None = None
    days_after: int | None = None
    next_md: tuple[int, int] | None = None
    min_days: int = 0
    on_md: tuple[int, int] | None = None

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> Rule:
        trigger, due = raw.get("trigger", {}), raw.get("due", {})
        if raw.get("kind") not in KINDS:
            raise ValueError(f"rule {raw.get('id')!r}: kind must be one of {sorted(KINDS)}")
        if sum(key in due for key in ("days_after", "next", "on")) != 1:
            raise ValueError(f"rule {raw['id']!r}: due needs exactly one of days_after, next, on")
        season = trigger.get("season")
        rule = cls(
            id=str(raw["id"]), kind=raw["kind"], message=str(raw["message"]),
            visit_action=trigger.get("visit_action"),
            species=frozenset(trigger["species"]) if trigger.get("species") else None,
            phenology=trigger.get("phenology"),
            no_activity_since=_month_day(trigger["no_activity_since"]) if trigger.get("no_activity_since") else None,
            season=(_month_day(season[0]), _month_day(season[1])) if season else None,
            days_after=int(due["days_after"]) if "days_after" in due else None,
            next_md=_month_day(due["next"]) if "next" in due else None,
            min_days=int(due.get("min_days", 0)),
            on_md=_month_day(due["on"]) if "on" in due else None,
        )
        if rule.phenology not in (None, "fruiting"):
            raise ValueError(f"rule {rule.id!r}: the only phenology trigger is 'fruiting'")
        if rule.visit_action is not None and rule.on_md is not None:
            raise ValueError(f"rule {rule.id!r}: a visit rule is due days_after or next, not on a fixed day")
        if rule.visit_action is None and rule.next_md is not None:
            raise ValueError(f"rule {rule.id!r}: a patch rule is due on a fixed day or days_after")
        return rule

    @property
    def per_visit(self) -> bool:
        return self.visit_action is not None


@dataclass(frozen=True)
class ReminderRules:
    rules: tuple[Rule, ...]
    timezone: ZoneInfo
    revisit_window_days: int = 14

    @classmethod
    def load(cls, path: Path) -> ReminderRules:
        document = json.loads(path.read_text())
        rules = tuple(Rule.parse(raw) for raw in document["rules"])
        ids = [r.id for r in rules]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{path}: rule ids must be unique")
        return cls(rules, ZoneInfo(document.get("timezone", "America/New_York")),
                   int(document.get("revisit_counts_within_days", 14)))


@dataclass(frozen=True)
class PatchFacts:
    id: str
    property_id: str | None
    species: str
    status: str
    fruiting: bool | None
    observed_at: datetime


@dataclass(frozen=True)
class VisitFacts:
    id: str
    patch_id: str
    at: datetime
    action: str


@dataclass(frozen=True)
class Derived:
    id: str
    rule: str
    kind: str
    patch_id: str
    property_id: str | None
    species: str
    due_date: date
    message: str
    source_visit_id: str | None = None


def _format(rule: Rule, patch: PatchFacts, visit_date: date | None) -> str:
    label = species_label(patch.species)
    values = {"species": label, "Species": label[:1].upper() + label[1:],
              "visit_date": f"{visit_date:%b} {visit_date.day}, {visit_date.year}" if visit_date else ""}
    return rule.message.format(**values)


def _in_season(today: date, season: tuple[tuple[int, int], tuple[int, int]]) -> bool:
    start, end = _on(today.year, season[0]), _on(today.year, season[1])
    return start <= today <= end if start <= end else today >= start or today <= end


def derive(rules: ReminderRules, patches: Iterable[PatchFacts], visits: Iterable[VisitFacts],
           today: date) -> dict[str, Derived]:
    tz = rules.timezone
    by_id = {p.id: p for p in patches}
    visits_by_patch: dict[str, list[VisitFacts]] = defaultdict(list)
    for v in visits:
        visits_by_patch[v.patch_id].append(v)
    for group in visits_by_patch.values():
        group.sort(key=lambda v: v.at)

    def local(value: datetime) -> date:
        return value.astimezone(tz).date()

    out: dict[str, Derived] = {}
    for rule in rules.rules:
        if rule.per_visit:
            for patch_id, group in visits_by_patch.items():
                patch = by_id.get(patch_id)
                if patch is None or (rule.species is not None and patch.species not in rule.species):
                    continue
                for visit in group:
                    if visit.action != rule.visit_action:
                        continue
                    visited = local(visit.at)
                    due = (visited + timedelta(days=rule.days_after) if rule.days_after is not None
                           else _next_on_or_after(visited + timedelta(days=rule.min_days), rule.next_md))
                    if (today - due).days > STALE_DAYS:
                        continue
                    counts_from = due - timedelta(days=rules.revisit_window_days)
                    if any(v.at > visit.at and local(v.at) >= counts_from for v in group):
                        continue
                    rid = f"rem:{rule.id}:{visit.id}"
                    out[rid] = Derived(rid, rule.id, rule.kind, patch.id, patch.property_id, patch.species, due,
                                       _format(rule, patch, visited), visit.id)
            continue
        if rule.season is not None and not _in_season(today, rule.season):
            continue
        for patch in by_id.values():
            if patch.status == "cleared" or (rule.species is not None and patch.species not in rule.species):
                continue
            if rule.phenology == "fruiting" and patch.fruiting is not True:
                continue
            if rule.no_activity_since is not None:
                last = max([local(patch.observed_at), *(local(v.at) for v in visits_by_patch.get(patch.id, []))])
                if last >= _on(today.year, rule.no_activity_since):
                    continue
            due = _on(today.year, rule.on_md) if rule.on_md else today + timedelta(days=rule.days_after or 0)
            rid = f"rem:{rule.id}:{patch.id}:{today.year}"
            out[rid] = Derived(rid, rule.id, rule.kind, patch.id, patch.property_id, patch.species, due,
                               _format(rule, patch, None))
    return out


def reminder_json(row: ReminderRow) -> dict[str, Any]:
    return {
        "id": row.id, "patch_id": row.patch_id, "property_id": row.property_id, "due_date": row.due_date,
        "kind": row.kind, "message": row.message, "status": row.status, "species": row.species, "rule": row.rule,
        "source_visit_id": row.source_visit_id, "created_at": iso_utc_ms(row.created_at),
        "updated_at": iso_utc_ms(row.updated_at),
    }


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _facts(session: Session) -> tuple[list[PatchFacts], list[VisitFacts]]:
    patches = []
    for row in session.exec(select(PatchRow)).all():
        phenology = (row.document or {}).get("phenology") or {}
        patches.append(PatchFacts(row.id, row.property_id, row.species, row.status, phenology.get("fruiting"),
                                  _utc(row.observed_at)))
    visits = [VisitFacts(v.id, v.patch_id, _utc(v.at), v.action) for v in session.exec(select(VisitRow)).all()]
    return patches, visits


class ReminderService:
    def __init__(self, engine: Engine, rules: ReminderRules, clock: Callable[[], datetime] = utcnow):
        self.engine = engine
        self.rules = rules
        self.clock = clock
        self._lock = threading.Lock()

    def today(self) -> date:
        return self.clock().astimezone(self.rules.timezone).date()

    def refresh(self) -> dict[str, int]:
        today = self.today()
        rule_ids = {r.id for r in self.rules.rules}
        with self._lock, Session(self.engine) as session:
            patches, visits = _facts(session)
            wanted = derive(self.rules, patches, visits, today)
            existing = {r.id: r for r in session.exec(select(ReminderRow)).all()}
            now = utcnow()
            added = closed = 0
            for rid, spec in wanted.items():
                if rid not in existing:
                    session.add(ReminderRow(id=rid, patch_id=spec.patch_id, property_id=spec.property_id,
                                            species=spec.species, due_date=spec.due_date.isoformat(), kind=spec.kind,
                                            message=spec.message, rule=spec.rule, source_visit_id=spec.source_visit_id,
                                            created_at=now, updated_at=now))
                    added += 1
            for rid, row in existing.items():
                if row.status == "open" and rid not in wanted and row.rule in rule_ids:
                    row.status, row.resolved_by, row.updated_at = "done", "auto", now
                    session.add(row)
                    closed += 1
            session.commit()
        return {"added": added, "closed": closed}

    def list(self, property_id: str | None = None, statuses: list[str] | None = None,
             within: list[str] | None = None) -> list[dict[str, Any]]:
        self.refresh()
        with Session(self.engine) as session:
            statement = select(ReminderRow)
            if property_id:
                statement = statement.where(ReminderRow.property_id == property_id)
            if within is not None:
                statement = statement.where(col(ReminderRow.property_id).in_(within))
            if statuses:
                statement = statement.where(col(ReminderRow.status).in_(statuses))
            rows = session.exec(statement.order_by(col(ReminderRow.due_date), col(ReminderRow.property_id),
                                                   col(ReminderRow.patch_id), col(ReminderRow.id))).all()
            return [reminder_json(r) for r in rows]

    def update(self, reminder_id: str, status: str) -> dict[str, Any]:
        with self._lock, Session(self.engine) as session:
            row = session.get(ReminderRow, reminder_id)
            if row is None:
                raise not_found("reminder", reminder_id)
            if status not in ("open", "done", "dismissed"):
                raise APIError(422, "invalid_request", f"unknown reminder status {status!r}")
            row.status, row.updated_at = status, utcnow()
            row.resolved_by = None if status == "open" else "coordinator"
            session.add(row)
            session.commit()
            session.refresh(row)
            return reminder_json(row)
