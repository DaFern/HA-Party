"""Party rules. State is JSON-compatible; clocks and I/O belong to the host."""

from copy import deepcopy
from datetime import datetime, time, timedelta
from re import fullmatch
from uuid import uuid4

MAX_PLANS = 32
MAX_ROWS = 40
MOMENT_GRACE = 60
WARNING = 5 * 60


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


def _plan(data: dict) -> dict:
    """Build a fresh plan from an allow-list, never store client state."""
    activities, moments = [], []
    seen = set()
    for row in _rows(data.get("activities")):
        name = _name(row.get("name"))
        if name.casefold() in seen:
            raise ValueError("Give each activity a different name.")
        seen.add(name.casefold())
        minutes, short = row.get("minutes"), row.get("short")
        if not (type(minutes) is int and type(short) is int and 1 <= short <= minutes <= 720):
            raise ValueError("Use 1–720 minutes. Short cannot exceed Normal.")
        priority = row.get("priority")
        if priority not in ("optional", "must"):
            raise ValueError("Choose Optional or Must play.")
        activities.append({
            "name": name, "minutes": minutes, "short": short, "priority": priority,
        })
    seen.clear()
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
    return {"name": _name(data.get("name")), "activities": activities, "moments": moments}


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
        "status": [row["priority"] for row in plan["activities"]],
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


def _activity(live: dict, plan: dict, cmd: dict, stamp: int, events: list) -> None:
    op, current = cmd["op"], live["current"]
    if op == "pace":
        live["pace"] = "short" if live["pace"] == "normal" else "normal"
        return
    if op in ("play", "priority"):
        index = cmd.get("index")
        if type(index) is not int or not 0 <= index < len(live["status"]):
            raise ValueError("Unknown activity.")
        if current and current["index"] == index:
            raise ValueError("That activity is already running.")
        if op == "priority":
            if cmd.get("value") not in ("must", "optional", "skipped"):
                raise ValueError("Choose a priority.")
            live["status"][index] = cmd["value"]
            return
    elif not current or op not in ("finish", "skip", "extend", "keep"):
        raise ValueError("That control is unavailable.")

    if op == "extend":
        current.update(due=max(stamp, current["due"] or 0) + 600, warned=False, over=False)
        return
    if op == "keep":
        current.update(due=None, warned=True, over=False)
        return
    if current:
        status = "skipped" if op == "skip" else "done"
        live["status"][current["index"]] = status
        events.append({"kind": "activity_" + status, "name": current["name"]})
        live["current"] = None
    if op == "play":
        row = plan["activities"][index]
        duration = row["short" if live["pace"] == "short" else "minutes"] * 60
        live["current"] = {
            "index": index, "name": row["name"], "started": stamp,
            "due": stamp + duration, "warned": duration <= WARNING, "over": False,
        }
        live["status"][index] = "playing"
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
            else:
                _activity(live, plans[live["plan"]], cmd, stamp, events)
        else:
            key = cmd.get("id")
            if key is not None and (not isinstance(key, str) or key not in plans):
                raise ValueError("Unknown party.")
            if op == "save":
                if key is None and len(plans) >= MAX_PLANS:
                    raise ValueError("You can save up to 32 parties.")
                plan = _plan(cmd)
                if any(k != key and p["name"].casefold() == plan["name"].casefold()
                       for k, p in plans.items()):
                    raise ValueError("Choose a different party name.")
                plans[key or uuid4().hex] = plan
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
