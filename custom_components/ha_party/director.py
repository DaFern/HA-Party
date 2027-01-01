"""Party rules. State is JSON-compatible; clocks and I/O belong to the host."""

from copy import deepcopy
from datetime import datetime, time, timedelta
from re import fullmatch
from uuid import uuid4

MAX_PLANS = 32
MAX_ROWS = 40
MOMENT_GRACE = 60
WARNING = 5 * 60
DEFAULTS = {"minutes": 20, "short": 10, "priority": "optional", "gap": 5}


class Conflict(ValueError):
    """A different host or a timer has already changed this session."""


def empty_state() -> dict:
    return {"plans": {}, "live": None, "revision": 0}


def _name(value: object) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 64:
        raise ValueError("Use a name of 1 to 64 characters.")
    if not value.isprintable():
        raise ValueError("Names must use printable characters.")
    return value.strip()


def _rows(rows: object) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError("Use at most 40 entries per section.")
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("Invalid entry.")
    return rows


def _settings(row: dict) -> dict:
    minutes, short = row.get("minutes"), row.get("short")
    if not (type(minutes) is int and type(short) is int and 1 <= short <= minutes <= 720):
        raise ValueError("Use 1–720 minutes. Short cannot exceed Normal.")
    priority = row.get("priority")
    if priority not in ("optional", "must"):
        raise ValueError("Choose Optional or Must play.")
    return {"minutes": minutes, "short": short, "priority": priority}


def _lineup(rows: object, previous: list[dict]) -> list[dict]:
    """Only an existing row in this line-up may retain its identity."""
    available = {row["id"] for row in previous}
    activities = []
    seen = set()
    for row in _rows(rows):
        name = _name(row.get("name"))
        if name.casefold() in seen:
            raise ValueError("Give each activity a different name.")
        seen.add(name.casefold())
        key = row.get("id")
        if key is None:
            key = uuid4().hex
        elif not isinstance(key, str) or key not in available:
            raise ValueError("Unknown or repeated activity ID.")
        else:
            available.remove(key)
        activities.append({"id": key, "name": name, **_settings(row)})
    return activities


def _plan(data: dict, previous: list[dict]) -> dict:
    """Build a fresh plan from an allow-list, never store client state."""
    defaults = data.get("defaults", DEFAULTS)
    if not isinstance(defaults, dict) or type(defaults.get("gap")) is not int:
        raise ValueError("Choose a changeover length.")
    if not 0 <= defaults["gap"] <= 60:
        raise ValueError("Use 0–60 minutes for changeovers.")
    moments = []
    seen = set()
    for row in _rows(data.get("moments")):
        name = _name(row.get("name"))
        clock = row.get("time")
        if not isinstance(clock, str) or not fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock):
            raise ValueError("Set each moment’s time in 24-hour format.")
        key = (clock, name.casefold())
        if key in seen:
            raise ValueError("Remove the duplicate moment.")
        seen.add(key)
        moments.append({"name": name, "time": clock})
    return {
        "name": _name(data.get("name")),
        "activities": _lineup(data.get("activities"), previous),
        "defaults": {**_settings(defaults), "gap": defaults["gap"]},
        "moments": moments,
    }


def _save(plans: dict, data: dict, key: str | None = None) -> None:
    if key is None and len(plans) >= MAX_PLANS:
        raise ValueError("You can save up to 32 parties.")
    plan = _plan(data, plans[key]["activities"] if key else [])
    if any(k != key and p["name"].casefold() == plan["name"].casefold()
           for k, p in plans.items()):
        raise ValueError("Choose a different party name.")
    plans[key or uuid4().hex] = plan


def _upgrade(state: dict) -> None:
    """Upgrade 0.1 plans and in-flight timers together on the first wake."""
    for plan in state["plans"].values():
        if "defaults" not in plan:
            plan["defaults"] = DEFAULTS.copy()
        for row in plan["activities"]:
            if "id" not in row:
                row["id"] = uuid4().hex
    live = state["live"]
    if live and "activities" not in live:
        rows = live["activities"] = deepcopy(state["plans"][live["plan"]]["activities"])
        live["status"] = {r["id"]: s for r, s in zip(rows, live["status"], strict=True)}
        for row in rows:
            if (status := live["status"][row["id"]]) in ("must", "optional"):
                row["priority"] = status
        if current := live["current"]:
            current["id"] = rows[current.pop("index")]["id"]


def _next_time(now: datetime, clock: str) -> int:
    """Next local occurrence, including the current minute. Skip DST gaps."""
    for days in range(3):
        local = datetime.combine(now.date() + timedelta(days=days), time.fromisoformat(clock))
        for fold in (0, 1):
            candidate = local.replace(tzinfo=now.tzinfo, fold=fold)
            stamp = int(candidate.timestamp())
            actual = datetime.fromtimestamp(stamp, now.tzinfo)
            if actual.replace(tzinfo=None) == local and stamp + 60 > now.timestamp():
                return stamp
    raise ValueError("That local time is unavailable.")


def _start(key: str, plan: dict, now: datetime, pace: str) -> dict:
    if pace not in ("normal", "short"):
        raise ValueError("Choose a pace.")
    moments = sorted(
        (dict(**row, at=_next_time(now, row["time"]), status="pending")
         for row in plan["moments"]),
        key=lambda item: item["at"],
    )
    return {
        "plan": key,
        "session": uuid4().hex,
        "started": int(now.timestamp()),
        "pace": pace,
        "activities": deepcopy(plan["activities"]),
        "status": {row["id"]: row["priority"] for row in plan["activities"]},
        "current": None,
        "moments": moments,
    }


def next_wake(state: dict) -> int | None:
    """Only schedule the next outstanding deadline, even with no panel open."""
    if not (live := state["live"]):
        return None
    times = [m["at"] for m in live["moments"] if m["status"] == "pending"]
    current = live["current"]
    if current and current["due"] and not current["over"]:
        times.append(current["due"] - (0 if current["warned"] else WARNING))
    return min(times, default=None)


def _tick(live: dict, stamp: int, events: list) -> None:
    """Persist outcomes before announcing. Never replay stale scheduled cues."""
    for moment in live["moments"]:
        if moment["status"] != "pending" or moment["at"] > stamp:
            continue
        if stamp - moment["at"] >= MOMENT_GRACE:
            moment["status"] = "missed"
        else:
            moment["status"] = "fired"
            events.append({"kind": "moment", "name": moment["name"], "at": moment["at"]})

    current = live["current"]
    if not current or not current["due"] or current["over"]:
        return
    left = current["due"] - stamp
    if left <= 0:
        current.update(warned=True, over=True)
        events.append({"kind": "time_up", "name": current["name"]})
    elif left <= WARNING and not current["warned"]:
        current["warned"] = True
        events.append({"kind": "five_minutes", "name": current["name"]})


def _edit_tonight(live: dict, cmd: dict) -> None:
    """Undo only the line-up, never deadlines, events or game progress."""
    if cmd.get("session") != live["session"]:
        raise Conflict("That party has ended.")
    if cmd["op"] == "undo_lineup":
        if "undo" not in live:
            raise ValueError("There is no line-up edit to undo.")
        live.update(live.pop("undo"))
        return

    old = {r["id"]: r for r in live["activities"]}
    rows = _lineup(cmd.get("activities"), live["activities"])
    if (current := live["current"]) and old[current["id"]] not in rows:
        raise ValueError("Finish the running activity before changing or removing it.")
    statuses = {}
    for row in rows:
        key = row["id"]
        status = live["status"].get(key)
        if status not in ("playing", "done", "skipped"):
            status = row["priority"]
        statuses[key] = status
    if rows != live["activities"] or statuses != live["status"]:
        live["undo"] = {"activities": live["activities"], "status": live["status"]}
        live.update(activities=rows, status=statuses)


def _activity(live: dict, cmd: dict, stamp: int, events: list) -> None:
    op, current = cmd["op"], live["current"]
    if op == "pace":
        live["pace"] = "short" if live["pace"] == "normal" else "normal"
        return
    if op in ("play", "priority"):
        key = cmd.get("activity_id")
        if not isinstance(key, str) or key not in live["status"]:
            raise ValueError("Unknown activity.")
        if current and current["id"] == key:
            raise ValueError("That activity is already running.")
        row = next(r for r in live["activities"] if r["id"] == key)
        if op == "priority":
            if cmd.get("value") not in ("must", "optional", "skipped"):
                raise ValueError("Choose a priority.")
            if live["status"][key] == "done":
                raise ValueError("Play the activity again to reopen it.")
            live.pop("undo", None)
            live["status"][key] = cmd["value"]
            if cmd["value"] != "skipped":
                row["priority"] = cmd["value"]
            return
    elif not current or op not in ("finish", "skip", "extend", "keep"):
        raise ValueError("That control is unavailable.")

    if op == "extend":
        current.update(due=max(stamp, current["due"] or 0) + 600, warned=False, over=False)
        return
    if op == "keep":
        current.update(due=None, warned=True, over=False)
        return
    live.pop("undo", None)
    if current:
        status = "skipped" if op == "skip" else "done"
        live["status"][current["id"]] = status
        events.append({"kind": "activity_" + status, "name": current["name"]})
        live["current"] = None
    if op == "play":
        duration = row["short" if live["pace"] == "short" else "minutes"] * 60
        live["current"] = {
            "id": key, "name": row["name"], "started": stamp,
            "due": stamp + duration, "warned": duration <= WARNING, "over": False,
        }
        live["status"][key] = "playing"
        events.append({"kind": "activity_started", "name": row["name"]})


def transition(state: dict, cmd: dict | None, now: datetime) -> tuple[dict, list]:
    """Apply one host command or clock wakeup to an isolated candidate."""
    if now.tzinfo is None:
        raise ValueError("A local timezone is required.")
    if cmd is not None and (
        type(cmd.get("revision")) is not int or cmd["revision"] != state["revision"]
    ):
        raise Conflict("Party updated elsewhere. Review the latest controls.")
    candidate = deepcopy(state)
    _upgrade(candidate)
    plans, live = candidate["plans"], candidate["live"]
    events = []
    stamp = int(now.timestamp())
    if cmd is not None:
        op = cmd.get("op")
        if not isinstance(op, str):
            raise ValueError("Choose a command.")
        if live:
            if op == "end":
                events.append({"kind": "party_ended"})
                candidate["live"] = None
            elif op in ("edit_tonight", "undo_lineup"):
                _edit_tonight(live, cmd)
            elif op == "save_as":
                if cmd.get("session") != live["session"]:
                    raise Conflict("That party has ended.")
                _save(plans, {
                    **plans[live["plan"]], "name": cmd.get("name"),
                    "activities": [
                        {**row, "id": None} for row in live["activities"]
                    ],
                })
            else:
                _activity(live, cmd, stamp, events)
        else:
            key = cmd.get("id")
            if key is not None and (not isinstance(key, str) or key not in plans):
                raise ValueError("Unknown party.")
            if op == "save":
                _save(plans, cmd, key)
            elif op == "delete" and key:
                del plans[key]
            elif op == "start" and key:
                live = candidate["live"] = _start(key, plans[key], now, cmd.get("pace", "normal"))
                events.append({"kind": "party_started"})
            else:
                raise ValueError("That command needs a party.")
    if candidate["live"]:
        _tick(candidate["live"], stamp, events)
    if candidate != state:
        candidate["revision"] += 1
    for event in events:
        event.update(party=plans[live["plan"]]["name"], session=live["session"])
    return candidate, events
