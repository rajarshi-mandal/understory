from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from understory_api.demo_crew import DEMO_CREW, DEMO_ROSTER

REPO = Path(__file__).resolve().parents[3]
DEMO_PATCHES = REPO / "apps" / "ios" / "Understory" / "Resources" / "Data" / "demo_patches.geojson"
LEXINGTON = ZoneInfo("America/New_York")
EARTH_M = 6_371_008.8
TRAIL_MPS = 1.2
BRUSH_MPS = 0.5
SURVEY_MPS = 0.7
GPS_SIGMA_M = 1.6


SPECIES = {
    "oriental_bittersweet": "bittersweet", "knotweed": "knotweed", "burning_bush": "burning bush",
    "tree_of_heaven": "tree of heaven", "slf_egg_mass": "lanternfly egg mass", "slf_nymph": "lanternfly nymphs",
    "slf_adult": "lanternfly",
}
STARTED = {
    "oriental_bittersweet": "Started on the bittersweet. Clearing the brush around it first; vines are loaded with "
                            "berries, so we're bagging the fruit.",
    "knotweed": "I'm currently at the knotweed. I'll treat the whole group with herbicide while it's still green.",
    "burning_bush": "On the burning bush now. Bright red, easy to find. Pulling the small ones, wrench for the big "
                    "one.",
    "tree_of_heaven": "At the tree of heaven. Lots of seedlings around it, pulling them with the roots.",
    "slf_egg_mass": "Found the egg masses on the bark. Scraping them into a bag of sanitizer.",
}
HELP = {
    "knotweed": "This knotweed runs under the fence, bigger than mapped. Could someone licensed swing by after "
                "their stop?",
    "oriental_bittersweet": "The bittersweet here climbs all the way to the canopy. I could use another pair of "
                            "hands to drag vines to the pile.",
    "burning_bush": "Two big burning bushes here and only one weed wrench. Anyone nearby?",
    "tree_of_heaven": "More tree of heaven suckers than mapped. Could use help bagging them.",
}
FORMATION_M = 2.5


def log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def parse_speed(value: str) -> float:
    speed = float(value.lower().rstrip("x"))
    if speed <= 0:
        raise argparse.ArgumentTypeError("speed must be positive, e.g. 20x")
    return speed


class Plane:
    def __init__(self, lon0: float, lat0: float):
        self.lon0, self.lat0 = lon0, lat0
        self.kx = math.cos(math.radians(lat0)) * math.pi / 180 * EARTH_M
        self.ky = math.pi / 180 * EARTH_M

    def xy(self, lon: float, lat: float) -> tuple[float, float]:
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky

    def lonlat(self, x: float, y: float) -> tuple[float, float]:
        return self.lon0 + x / self.kx, self.lat0 + y / self.ky


def _length(points: list[tuple[float, float]]) -> list[float]:
    cum = [0.0]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
    return cum


def _at(points: list[tuple[float, float]], cum: list[float], d: float) -> tuple[float, float]:
    if d <= 0 or len(points) == 1:
        return points[0]
    if d >= cum[-1]:
        return points[-1]
    lo, hi = 0, len(cum) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if cum[mid] <= d:
            lo = mid
        else:
            hi = mid
    span = cum[hi] - cum[lo] or 1.0
    f = (d - cum[lo]) / span
    (x0, y0), (x1, y1) = points[lo], points[hi]
    return x0 + f * (x1 - x0), y0 + f * (y1 - y0)


def _slice(points: list[tuple[float, float]], cum: list[float], a: float, b: float) -> list[tuple[float, float]]:
    lo, hi = min(a, b), max(a, b)
    inner = [p for p, d in zip(points, cum, strict=True) if lo < d < hi]
    part = [_at(points, cum, lo), *inner, _at(points, cum, hi)]
    return part if a <= b else part[::-1]


def _nearest_on(points: list[tuple[float, float]], cum: list[float], target: tuple[float, float],
                lo: float, hi: float) -> float:
    best_d, best = math.inf, lo
    tx, ty = target
    for i in range(len(points) - 1):
        if cum[i + 1] < lo or cum[i] > hi:
            continue
        (x0, y0), (x1, y1) = points[i], points[i + 1]
        dx, dy = x1 - x0, y1 - y0
        seg = dx * dx + dy * dy
        f = 0.0 if seg == 0 else max(0.0, min(1.0, ((tx - x0) * dx + (ty - y0) * dy) / seg))
        px, py = x0 + f * dx, y0 + f * dy
        dist = math.hypot(tx - px, ty - py)
        along = cum[i] + f * (cum[i + 1] - cum[i])
        if dist < best_d and lo <= along <= hi:
            best_d, best = dist, along
    return best


@dataclass
class Leg:
    t0: float
    t1: float
    points: list[tuple[float, float]]
    kind: str
    stop: int | None = None
    cum: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.cum = _length(self.points)

    def position(self, t: float) -> tuple[float, float]:
        if self.t1 <= self.t0:
            return self.points[-1]
        f = min(1.0, max(0.0, (t - self.t0) / (self.t1 - self.t0)))
        return _at(self.points, self.cum, f * self.cum[-1])


@dataclass
class Stop:
    patch_id: str
    species: str
    work_min: float
    patch_xy: tuple[float, float]
    start_s: float = 0.0
    end_s: float = 0.0
    state: str = "pending"


@dataclass
class Walker:
    volunteer_id: str
    name: str
    legs: list[Leg]
    stops: list[Stop]
    rng: random.Random
    wander: tuple[float, float] = (0.0, 0.0)
    surveying: bool = False
    offset: tuple[float, float] = (0.0, 0.0)
    checks_off: bool = True

    @property
    def end_s(self) -> float:
        return self.legs[-1].t1 if self.legs else 0.0

    def leg_at(self, t: float) -> Leg:
        for leg in self.legs:
            if t < leg.t1:
                return leg
        return self.legs[-1]

    def position(self, t: float) -> tuple[float, float]:
        leg = self.leg_at(t)
        x, y = leg.position(t)
        x, y = x + self.offset[0], y + self.offset[1]
        if leg.kind in ("work", "look"):
            wx, wy = self.wander
            wx = max(-3.0, min(3.0, wx + self.rng.gauss(0, 0.6)))
            wy = max(-3.0, min(3.0, wy + self.rng.gauss(0, 0.6)))
            self.wander = (wx, wy)
            return x + wx, y + wy
        return x, y


def members_of(route: dict[str, Any]) -> list[str]:
    return [m["volunteer_id"] for m in route["members"]] if "members" in route else [route["volunteer_id"]]


def formation(k: int, n: int) -> tuple[float, float]:
    if k == 0 or n <= 1:
        return 0.0, 0.0
    angle = 2 * math.pi * (k - 1) / max(1, n - 1)
    return FORMATION_M * math.cos(angle), FORMATION_M * math.sin(angle)


def group_walkers(lead: Walker, route: dict[str, Any], names: dict[str, str], humans: set[str],
                  rng: random.Random) -> list[Walker]:
    members = members_of(route)
    has_human = any(m in humans for m in members)
    simulated = [m for m in members if m not in humans]
    return [Walker(m, names.get(m, m), lead.legs, lead.stops, random.Random(rng.random()), surveying=lead.surveying,
                   offset=formation(members.index(m), len(members)), checks_off=not has_human and m == simulated[0])
            for m in simulated]


def _out_and_back(path: list[tuple[float, float]], cum: list[float], at: int, along_m: float) -> tuple[int, int] | None:
    for back in range(at + 2, len(path), 2):
        tip = (at + back) // 2
        if cum[tip] - cum[at] > along_m + 1.0:
            return None
        if math.dist(path[back], path[at]) < 0.05 and all(
                math.dist(path[at + i], path[back - i]) < 0.05 for i in range(1, tip - at)):
            return tip, back
    return None


def build_walker(route: dict[str, Any], volunteer_id: str, name: str, nodes: dict[str, list[float]],
                 patches: dict[str, dict[str, Any]], plane: Plane, rng: random.Random,
                 walks: dict[str, float] | None = None) -> Walker:
    path = [plane.xy(lon, lat) for lon, lat, *_ in route["path"]["coordinates"]]
    cum = _length(path)
    legs: list[Leg] = []
    stops: list[Stop] = []
    t, at_d, vertex = 0.0, 0.0, 0
    for stop in route.get("stops", []):
        node = nodes.get(stop["node_id"])
        patch = patches.get(stop["patch_id"])
        if node is not None:
            nx, ny = plane.xy(*node[:2])
            best = min(range(vertex, len(path)), key=lambda k: math.hypot(path[k][0] - nx, path[k][1] - ny))
            vertex, node_d = best, cum[best]
        else:
            node_d = at_d
        patch_xy = plane.xy(patch["lon"], patch["lat"]) if patch else _at(path, cum, node_d)
        if node_d > at_d:
            legs.append(Leg(t, t + (node_d - at_d) / TRAIL_MPS, _slice(path, cum, at_d, node_d), "walk"))
            t = legs[-1].t1
        walk = _out_and_back(path, cum, vertex, (walks or {}).get(stop["patch_id"], 0.0)) if node is not None else None
        if walk is not None:
            step_d, back_d = cum[walk[0]], cum[walk[1]]
        else:
            step_d = _nearest_on(path, cum, patch_xy, max(0.0, node_d - 150), min(cum[-1], node_d + 150))
            back_d = node_d
        along = _slice(path, cum, node_d, step_d)
        brush = math.hypot(patch_xy[0] - along[-1][0], patch_xy[1] - along[-1][1])
        access_s = abs(step_d - node_d) / TRAIL_MPS + brush / BRUSH_MPS
        stop_s = float(stop["work_min"]) * 60 * rng.uniform(0.9, 1.1)
        if 2 * access_s > 0.6 * stop_s:
            access_s = 0.3 * stop_s
        work_s = max(60.0, stop_s - 2 * access_s)
        approach = [*along, patch_xy]
        legs.append(Leg(t, t + access_s, approach, "step"))
        info = Stop(stop["patch_id"], stop["species"], float(stop["work_min"]), patch_xy, start_s=legs[-1].t1)
        legs.append(Leg(info.start_s, info.start_s + work_s, [patch_xy], "work", stop=len(stops)))
        info.end_s = legs[-1].t1
        legs.append(Leg(info.end_s, info.end_s + access_s, approach[::-1], "step"))
        t, at_d = legs[-1].t1, back_d
        vertex = walk[1] if walk is not None else vertex
        stops.append(info)
    if cum[-1] > at_d:
        legs.append(Leg(t, t + (cum[-1] - at_d) / TRAIL_MPS, _slice(path, cum, at_d, cum[-1]), "walk"))
    if not legs:
        legs.append(Leg(0.0, 0.0, [path[0]], "idle"))
    return Walker(volunteer_id, name, legs, stops, rng)


def build_surveyor(volunteer_id: str, name: str, trail: list[list[float]], plane: Plane, rng: random.Random,
                   until_s: float) -> Walker:
    path = [plane.xy(lon, lat) for lon, lat, *_ in trail]
    cum = _length(path)
    legs: list[Leg] = []
    t, at_d, forward = rng.uniform(60, 240), 0.0, True
    legs.append(Leg(0.0, t, [path[0]], "idle"))
    while t < until_s and cum[-1] > 0:
        goal = cum[-1] if forward else 0.0
        step = min(rng.uniform(90, 220), abs(goal - at_d))
        to_d = goal if step >= abs(goal - at_d) else (at_d + step if forward else at_d - step)
        legs.append(Leg(t, t + step / SURVEY_MPS, _slice(path, cum, at_d, to_d), "walk"))
        t, at_d = legs[-1].t1, to_d
        legs.append(Leg(t, t + rng.uniform(30, 120), [_at(path, cum, at_d)], "look"))
        t = legs[-1].t1
        if at_d == goal:
            forward = not forward
    return Walker(volunteer_id, name, legs, [], rng, surveying=True)


class Api:
    def __init__(self, client: httpx.Client, key: str | None):
        self.client = client
        self.key = key or "dev"
        self.code: str | None = None

    def _headers(self, crew: bool) -> dict[str, str]:
        headers = {"X-Understory-Demo": "1"}
        if crew and self.code:
            headers["X-Workday-Code"] = self.code
        else:
            headers["X-Coordinator-Key"] = self.key
        return headers

    def call(self, method: str, path: str, crew: bool = False, retries: int = 3, **kwargs: Any) -> httpx.Response:
        for attempt in range(retries + 1):
            try:
                response = self.client.request(method, path, headers=self._headers(crew), **kwargs)
            except httpx.TransportError as error:
                if attempt == retries:
                    raise
                log(f"  {method} {path}: {type(error).__name__}, retrying")
                time.sleep(0.5 * (attempt + 1))
                continue
            if response.status_code >= 500 and attempt < retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            return response
        raise AssertionError("unreachable")

    def ok(self, method: str, path: str, crew: bool = False, **kwargs: Any) -> Any:
        response = self.call(method, path, crew, **kwargs)
        if response.status_code >= 400:
            raise SystemExit(f"{method} {path} failed: HTTP {response.status_code} {response.text[:400]}")
        return response.json()


@dataclass
class Script:
    at_s: float
    walker: Walker
    kind: str
    body: str
    photo: bool = False
    sent: bool = False
    from_leader: bool = False


def plan_messages(walkers: list[Walker], rng: random.Random, leader_id: str | None = None) -> list[Script]:
    lead = next((w for w in walkers if w.volunteer_id == leader_id), None)
    crew = [w for w in walkers if w is not lead]
    busy = [w for w in crew if w.stops]
    if not busy:
        return []
    script: list[Script] = []
    others = [w for w in busy if lead is None or w.stops is not lead.stops]
    first = min(others or busy, key=lambda w: w.stops[0].start_s)
    stop = first.stops[0]
    script.append(Script(stop.start_s + 25, first, "status",
                         STARTED.get(stop.species, f"Started on the {SPECIES.get(stop.species, 'first patch')}.")))
    script.append(Script(stop.start_s + 115, first, "text", "Perfect!", from_leader=True))
    horizon = max(w.end_s for w in busy)
    surveyors = [w for w in crew if w.surveying]
    finder = rng.choice(surveyors or [w for w in busy if w is not first] or busy)
    found_s = 0.45 * horizon if finder.surveying else min(0.45 * horizon, finder.end_s * 0.8)
    script.append(Script(found_s, finder, "found",
                         "Found more bittersweet climbing an oak about 15 m off the trail (photo attached).",
                         photo=True))
    script.append(Script(found_s + 90, finder, "text", "Noted, it looks like a large patch so we probably won't have "
                         "time on today's schedule.", from_leader=True))
    stops = [(w, s) for w in busy for s in w.stops]
    later = [(w, s) for w, s in stops if s.start_s > 0.3 * horizon]
    pool = later or [(w, s) for w, s in stops if w is not first] or stops
    helper, stop = max(pool, key=lambda ws: ws[1].work_min)
    help_s = stop.start_s + 0.4 * (stop.end_s - stop.start_s)
    script.append(Script(help_s, helper, "help",
                         HELP.get(stop.species, "Could use a hand at my stop when someone is free.")))
    script.append(Script(help_s + 60, helper, "text", "I'm on my way!", from_leader=True))
    return sorted(script, key=lambda m: m.at_s)


def find_photo(api: Api, property_ids: list[str]) -> str | None:
    found: list[tuple[int, str]] = []
    for pid in property_ids:
        features = api.ok("GET", "/patches", params={"property_id": pid}).get("features", [])
        for feature in features:
            props = feature.get("properties", {})
            for photo in props.get("photos") or []:
                if str(photo.get("url", "")).startswith("photos/"):
                    found.append((0 if props.get("species") == "oriental_bittersweet" else 1, photo["id"]))
    return min(found)[1] if found else None


def replay(api: Api, workday_id: str, speed: float, humans: set[str], seed: int = 2026, tick_s: float = 1.0,
           start: bool = False, end: bool = False, wait_s: float = 600.0, messages: bool = True,
           clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    workday = api.ok("GET", f"/workdays/{workday_id}")
    if workday["status"] in ("draft", "done"):
        raise SystemExit(f"{workday_id} is {workday['status']}: publish it (and don't end it) before replaying")
    api.code = workday["join_code"]
    if workday["status"] == "published":
        if start:
            workday = api.ok("POST", f"/workdays/{workday_id}/start")
            log("Started the workday")
        else:
            log("Waiting for the leader to start the workday (or pass --start)...")
            deadline = clock() + wait_s
            while workday["status"] == "published":
                if clock() > deadline:
                    raise SystemExit("The workday was not started")
                sleep(2.0)
                workday = api.ok("GET", f"/workdays/{workday_id}")
    if workday["status"] != "live":
        raise SystemExit(f"{workday_id} is {workday['status']}, not live")

    rng = random.Random(seed)
    names = {v["id"]: v["name"] for v in workday["volunteers"]}
    patches = {p["id"]: p for p in workday["patches"]}
    nodes = workday["nodes"]
    walks = {t["patch_id"]: t.get("along_trail_m", 0.0) for t in workday["plan"].get("tasks", [])}
    routes = [r for r in workday["plan"]["routes"] if any(m not in humans for m in members_of(r))]
    origin = routes[0]["path"]["coordinates"][0] if routes else [-71.2338, 42.4727]
    plane = Plane(origin[0], origin[1])
    walkers: list[Walker] = []
    for r in routes:
        if r["stops"]:
            lead = build_walker(r, members_of(r)[0], "", nodes, patches, plane, random.Random(rng.random()), walks)
            walkers += group_walkers(lead, r, names, humans, rng)
    horizon = max((w.end_s for w in walkers), default=0.0)
    trails = sorted((r["path"]["coordinates"] for r in workday["plan"]["routes"] if r["stops"]), key=len, reverse=True)
    for i, r in enumerate(r for r in routes if not r["stops"]):
        trail = trails[i % len(trails)] if trails else r["path"]["coordinates"]
        lead = build_surveyor(members_of(r)[0], "", trail, plane, random.Random(rng.random()), horizon)
        walkers += group_walkers(lead, r, names, humans, rng)
    done_already = {t["patch_id"] for t in workday["tasks"] if t["status"] in ("done", "skipped")}
    for walker in walkers:
        for stop in walker.stops:
            if stop.patch_id in done_already:
                stop.state = "done"
    updaters = [w for w in walkers if w.checks_off]
    script = plan_messages(walkers, rng, workday["leader_id"]) if messages else []
    photo_id = find_photo(api, workday["property_ids"]) if any(m.photo for m in script) else None
    log(f"Replaying {len(walkers)} volunteers ({', '.join(w.name for w in walkers) or 'none'}) at {speed:g}x: "
        f"{horizon / 60:.0f} planned minutes in {horizon / speed / 60:.1f} real minutes")

    for walker in walkers:
        api.ok("PUT", f"/workdays/{workday_id}/sharing", crew=True,
               json={"volunteer_id": walker.volunteer_id, "sharing": True})

    stats = {"pings": 0, "tasks_done": 0, "messages": 0}
    began = clock()
    lag = (datetime.now(UTC) - datetime.fromisoformat(workday["started_at"])).total_seconds()
    if 0 < lag < 60:
        began -= lag
    last_pinged: dict[str, float] = {}
    while True:
        t = (clock() - began) * speed
        pings = []
        for walker in updaters:
            for i, stop in enumerate(walker.stops):
                if stop.state == "pending" and t >= stop.start_s:
                    response = api.call("PUT", f"/workdays/{workday_id}/tasks/{stop.patch_id}", crew=True,
                                        json={"status": "in_progress", "volunteer_id": walker.volunteer_id})
                    if response.status_code == 409:
                        log("The leader ended the workday; stopping")
                        return stats
                    stop.state = "in_progress"
                    log(f"  {walker.name} is working on {SPECIES.get(stop.species, stop.species)} "
                        f"(stop {i + 1}/{len(walker.stops)})")
                if stop.state == "in_progress" and t >= stop.end_s:
                    api.call("PUT", f"/workdays/{workday_id}/tasks/{stop.patch_id}", crew=True,
                             json={"status": "done", "volunteer_id": walker.volunteer_id})
                    stop.state = "done"
                    stats["tasks_done"] += 1
                    log(f"  {walker.name} finished {SPECIES.get(stop.species, stop.species)}")
        for walker in walkers:
            finished = t > (horizon if walker.surveying else walker.end_s) + 60
            if finished and clock() - last_pinged.get(walker.volunteer_id, -1e9) < 10:
                continue
            x, y = walker.position(t)
            x, y = x + rng.gauss(0, GPS_SIGMA_M), y + rng.gauss(0, GPS_SIGMA_M)
            ahead = walker.position(t + 5)
            heading = (math.degrees(math.atan2(ahead[0] - x, ahead[1] - y)) + 360) % 360
            lon, lat = plane.lonlat(x, y)
            pings.append({"workday_id": workday_id, "volunteer_id": walker.volunteer_id, "lat": round(lat, 7),
                          "lon": round(lon, 7), "accuracy_m": round(rng.uniform(4, 9), 1),
                          "heading_deg": round(heading, 1), "at": datetime.now(UTC).isoformat()})
            last_pinged[walker.volunteer_id] = clock()
        if pings:
            response = api.call("POST", f"/workdays/{workday_id}/locations", crew=True, json=pings)
            if response.status_code == 409:
                log("The leader ended the workday; stopping")
                return stats
            if response.status_code < 300:
                stats["pings"] += response.json()["accepted"]
        for message in script:
            if not message.sent and t >= message.at_s and message.from_leader:
                message.sent = True
                if workday["leader_id"] not in humans:
                    api.call("POST", f"/workdays/{workday_id}/messages", json={
                        "from_id": workday["leader_id"], "to_id": message.walker.volunteer_id, "kind": message.kind,
                        "body": message.body})
                    log(f"  leader → {message.walker.name}: {message.body}")
            elif not message.sent and t >= message.at_s:
                body: dict[str, Any] = {"from_id": message.walker.volunteer_id, "kind": message.kind,
                                        "body": message.body}
                if message.photo:
                    x, y = message.walker.position(t)
                    lon, lat = plane.lonlat(x + 11, y + 7)
                    body.update({"lat": round(lat, 7), "lon": round(lon, 7)})
                    if photo_id:
                        body["photo_id"] = photo_id
                api.call("POST", f"/workdays/{workday_id}/messages", crew=True, json=body)
                message.sent = True
                stats["messages"] += 1
                log(f"  {message.walker.name} → leader ({message.kind}): {message.body}")
        if t > horizon + 120 and all(m.sent for m in script):
            break
        sleep(tick_s)
    log(f"Replay finished: {stats['tasks_done']} tasks done, {stats['pings']} pings, {stats['messages']} messages")
    if end:
        api.ok("POST", f"/workdays/{workday_id}/end")
        log("Ended the workday (pings purged, aggregates kept)")
    return stats


def setup(api: Api, args: argparse.Namespace) -> str:
    roster = {v["id"]: v for v in api.ok("GET", "/volunteers")}
    for volunteer in DEMO_ROSTER:
        if volunteer["id"] not in roster:
            api.ok("PUT", f"/volunteers/{volunteer['id']}", json={k: v for k, v in volunteer.items() if k != "id"})
            log(f"Added {volunteer['name']} to the roster")
    if args.demo_patches:
        features = json.loads(DEMO_PATCHES.read_text())["features"]
        for feature in features:
            api.ok("PUT", f"/patches/{feature['id']}", json=feature)
        log(f"Loaded {len(features)} demo patches (ids demo-*) from {DEMO_PATCHES.relative_to(REPO)}")
    day = args.date or datetime.now(LEXINGTON).date().isoformat()
    crew = args.crew.split(",") if args.crew else DEMO_CREW
    log(f"Planning {day} for {', '.join(crew)} at {args.properties} (the planner and simulator take a few seconds)")
    workday = api.ok("POST", "/workdays", timeout=180, json={
        "date": day, "start_time": args.start_time, "property_ids": args.properties.split(","),
        "leader_id": args.leader, "volunteer_ids": crew, "minutes_available": int(args.hours * 60)})
    workday = api.ok("POST", f"/workdays/{workday['id']}/publish")
    api.ok("POST", f"/workdays/{workday['id']}/start")
    stops = sum(len(r["stops"]) for r in workday["plan"]["routes"])
    log(f"Workday {workday['id']} is live: {stops} tasks, join code {workday['join_code']}")
    return workday["id"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workday", help="Workday id (published or live)")
    parser.add_argument("--speed", type=parse_speed, default=20.0, help="Time compression, e.g. 20x (default)")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="API base URL")
    parser.add_argument("--key", default=None, help="X-Coordinator-Key (default $UNDERSTORY_COORDINATOR_KEY)")
    parser.add_argument("--human", action="append", default=[], metavar="VOLUNTEER_ID",
                        help="A volunteer on a real phone: not simulated (repeatable)")
    parser.add_argument("--start", action="store_true", help="Start a published workday instead of waiting")
    parser.add_argument("--end", action="store_true", help="End the workday when the replay finishes")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--tick", type=float, default=1.0, help="Real seconds between position batches")
    parser.add_argument("--no-messages", action="store_true")
    group = parser.add_argument_group("--setup: create a workday first")
    group.add_argument("--setup", action="store_true", help="Roster, plan, publish and start a workday, then replay")
    group.add_argument("--demo-patches", action="store_true",
                       help="Load the iOS app's 14 demo patches (ids demo-*) into the API first")
    group.add_argument("--properties", default="turning-mill-pond")
    group.add_argument("--crew", default=None, help=f"Comma-separated volunteer ids (default {','.join(DEMO_CREW)})")
    group.add_argument("--leader", default="v-rajarshi")
    group.add_argument("--date", default=None, help="ISO date (default: today in Lexington)")
    group.add_argument("--start-time", default="09:00")
    group.add_argument("--hours", type=float, default=1.5, help="An evening workday by default (1.5)")
    args = parser.parse_args(argv)
    if not args.workday and not args.setup:
        parser.error("pass --workday <id>, or --setup to create one")

    key = args.key or os.environ.get("UNDERSTORY_COORDINATOR_KEY")
    with httpx.Client(base_url=args.api.rstrip("/"), timeout=30) as client:
        api = Api(client, key)
        workday_id = setup(api, args) if args.setup else args.workday
        try:
            replay(api, workday_id, args.speed, set(args.human), seed=args.seed, tick_s=args.tick, start=args.start,
                   end=args.end, messages=not args.no_messages)
        except KeyboardInterrupt:
            log("Stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
