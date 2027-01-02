"""Party rules. State is JSON-compatible; clocks and I/O belong to the host."""

from copy import deepcopy
from datetime import datetime, time, timedelta
from re import fullmatch
from uuid import uuid4

if __package__:
    from . import games, programmes
else:  # Standalone Director without Home Assistant.
    import games
    import programmes

MAX_PLANS = 32
MAX_ROWS = 40
MOMENT_GRACE = 60
WARNING = 5 * 60
GROUP_WINDOW = 10
PROMPT_LIFE = 600
GUEST_OPS = ("check_in", "walk_in", "leave", "undo_guest", "cancel_welcome", "suggest")
DEFAULTS = {"minutes": 20, "short": 10, "priority": "optional", "gap": 5}


class Conflict(ValueError):
    """A different host or a timer has already changed this session."""


def empty_state() -> dict:
    return {"plans": {}, "live": None, "revision": 0, "hosts": {}}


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
        sound = row.get("sound", "keep")
        if sound not in ("keep", "speak", "pause"):
            raise ValueError("Choose how this activity uses music.")
        settings = {"sound": sound} if sound != "keep" else {}
        settings.update(programmes.effects(row))
        if "game" in row:
            settings["game"] = games.settings(row["game"])
            if settings["game"]["kind"] == "music":
                settings["sound"] = "pause"
        activities.append({"id": key, "name": name, **_settings(row), **settings})
    return activities


def _guest(row: dict) -> dict:
    """Guest preferences are opt-in. Attendance never comes from a plan."""
    guest = {"name": _name(row.get("name")), "on_air": row.get("on_air", False)}
    if type(guest["on_air"]) is not bool:
        raise ValueError("Choose whether to use this name on air.")
    for field, limit in (("group", 64), ("pronunciation", 100), ("line", 240),
                         ("note", 500), ("source", 255)):
        value = row.get(field, "")
        if not isinstance(value, str) or len(value) > limit or not value.isprintable():
            raise ValueError(f"Use up to {limit} printable characters for {field}.")
        guest[field] = value.strip()
    if guest["source"] and not fullmatch(
        r"(?:person|device_tracker|binary_sensor)\.[a-z0-9_]+", guest["source"]
    ):
        raise ValueError("Select a person, tracker or binary sensor.")
    return guest


def _guests(rows: object) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > 200 or not all(isinstance(r, dict) for r in rows):
        raise ValueError("Use up to 200 guests.")
    return [{"id": uuid4().hex, **_guest(row)} for row in rows]


def music_settings(data):
    """Persist preferences only. Membership and queue identity belong to MA."""
    if not isinstance(data, dict) or len(data) > 16:
        raise ValueError("Check the music settings.")
    mode = data.get("mode", "off")
    if mode == "off":
        return {"mode": "off"}
    target, playlist = data.get("target"), data.get("playlist", "")
    rooms = data.get("rooms", {})
    if (mode not in ("current", "playlist") or not isinstance(rooms, dict)
            or len(rooms) > 64):
        raise ValueError("Choose a music source and up to 64 room presets.")
    for key in (target, *rooms):
        if not isinstance(key, str) or not fullmatch(r"media_player\.[a-z0-9_]{1,240}", key):
            raise ValueError("Choose a Music Assistant player.")
    if mode == "playlist" and (
        not isinstance(playlist, str) or not playlist.isprintable()
        or not 1 <= len(playlist.strip()) <= 240
        or ("://" in playlist and not fullmatch(r"[\w.-]+://playlist/[^?#\s]+", playlist))
    ):
        raise ValueError("Enter a playlist name or Music Assistant playlist URI.")
    config = {"mode": mode, "target": target, "rooms": {},
              "playlist": playlist.strip() if mode == "playlist" else ""}
    for key, default in (("keep", True), ("speakers", False), ("stop", False)):
        if type(value := data.get(key, default)) is not bool:
            raise ValueError("Check the music options.")
        config[key] = value
    if mode != "playlist":
        config["stop"] = False
    for entity, row in rooms.items():
        if not isinstance(row, dict) or len(row) > 6:
            raise ValueError("Check the room preset.")
        preset = config["rooms"][entity] = {}
        for field, default in (("limit", 100), ("level", None), ("boost", 0)):
            value = row.get(field, default)
            if field == "level" and value is None:
                continue
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError("Use whole percentages from 0 to 100.")
            preset[field] = value
        if preset.get("level", 0) > preset["limit"]:
            raise ValueError("A room level exceeds its limit.")
    return config


def activity_sound(live):
    if live and (current := live["current"]):
        return next(r.get("sound", "keep") for r in live["activities"] if r["id"] == current["id"])
    return "keep"


def _plan(data: dict, previous: list[dict]) -> dict:
    """Build a fresh plan from an allow-list, never store client state."""
    defaults = data.get("defaults", DEFAULTS)
    if not isinstance(defaults, dict) or type(defaults.get("gap")) is not int:
        raise ValueError("Choose a changeover length.")
    if not 0 <= defaults["gap"] <= 60:
        raise ValueError("Use 0–60 minutes for changeovers.")
    activities = _lineup(data.get("activities"), previous)
    moments = []
    seen = set()
    for row in _rows(data.get("moments")):
        name = _name(row.get("name"))
        moment = programmes.moment(row, name, activities, data["activities"])
        key = (moment["time"], name.casefold())
        if key in seen:
            raise ValueError("Remove the duplicate moment.")
        seen.add(key)
        moments.append(moment)
    return {
        "name": _name(data.get("name")),
        "activities": activities,
        "look": programmes.text(data.get("look", "")),
        "defaults": {**_settings(defaults), "gap": defaults["gap"]},
        "moments": moments,
        "guests": _guests(data.get("guests", [])),
        "music": music_settings(data.get("music", {})),
    }


def _save(plans: dict, data: dict, key: str | None = None) -> dict:
    if key is None and len(plans) >= MAX_PLANS:
        raise ValueError("You can save up to 32 parties.")
    if key and "guests" not in data:
        data = {**data, "guests": plans[key]["guests"]}
    if key and "music" not in data:
        data = {**data, "music": plans[key].get("music", {})}
    plan = _plan(data, plans[key]["activities"] if key else [])
    for section in ("guests", "moments"):
        available = {r["id"] for r in plans[key][section]} if key else set()
        for row, supplied in zip(plan[section], data.get(section, []), strict=True):
            old = supplied.get("id")
            if isinstance(old, str) and old in available:
                available.remove(old)
                row["id"] = old
            elif "id" not in row:
                row["id"] = uuid4().hex
    if any(k != key and p["name"].casefold() == plan["name"].casefold()
           for k, p in plans.items()):
        raise ValueError("Choose a different party name.")
    plans[key or uuid4().hex] = plan
    return plan


def _upgrade(state: dict) -> None:
    """Upgrade 0.1 plans and in-flight timers together on the first wake."""
    state.setdefault("hosts", {})
    for plan in state["plans"].values():
        plan.setdefault("guests", [])
        if "defaults" not in plan:
            plan["defaults"] = DEFAULTS.copy()
        for row in plan["activities"] + plan["moments"] + plan["guests"]:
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
    if live and "guests" not in live:
        live.update(_attendance(state["plans"][live["plan"]]))


def _attendance(plan: dict) -> dict:
    return {
        "guests": {g["id"]: {**g, "status": "expected"} for g in plan["guests"]},
        "welcomed": [], "queued": [], "prompts": {}, "hinted": {},
    }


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
        (dict(**row, at=_next_time(now, row["time"]) if row["time"] else None,
              status="pending" if row["time"] else "ready" if row["trigger"] == "tap" else "waiting")
         for row in plan["moments"]),
        key=lambda item: item["at"] or float("inf"),
    )
    return {
        "plan": key,
        "session": uuid4().hex,
        "started": int(now.timestamp()),
        "pace": pace,
        **_attendance(plan),
        "activities": deepcopy(plan["activities"]),
        "status": {row["id"]: row["priority"] for row in plan["activities"]},
        "current": None,
        "moments": moments,
    }


def next_wake(state: dict) -> int | None:
    """Only schedule the next outstanding deadline, even with no panel open."""
    if not (live := state["live"]):
        return None
    times = [t for m in live["moments"] for t in programmes.deadlines(m)]
    for prompt in live.get("prompts", {}).values():
        times.append(prompt["send_at"] if not prompt["ready"] else prompt["expires"])
    current = live["current"]
    if current and current["due"] and not current["over"]:
        times.append(current["due"] - (0 if current["warned"] else WARNING))
    return min(times, default=None)


def _playing(live: dict) -> str | None:
    return live["current"]["id"] if live["current"] else None


def _prompt(live: dict, kind: str, stamp: int, ids=()) -> None:
    """Never change the subjects of an issued action in place."""
    send_at = stamp
    if ids:
        send_at += GROUP_WINDOW
        for key, old in list(live["prompts"].items()):
            if (old["kind"] == kind and old["send_at"] > stamp
                    and old["activity"] == _playing(live)):
                send_at = old["send_at"]
                ids = list(dict.fromkeys([*old["ids"], *ids]))
                del live["prompts"][key]
    expires = live["current"]["due"] if kind == "warning" else stamp + PROMPT_LIFE
    key = uuid4().hex
    live["prompts"][key] = {
        "id": key, "session": live["session"], "activity": _playing(live),
        "kind": kind, "ids": list(ids), "send_at": send_at,
        "ready": send_at <= stamp, "expires": expires,
    }


def _withdraw(live: dict, ids: list, stamp: int) -> None:
    """Cancel for these guests only; reissue any remaining group with a fresh ID."""
    live["queued"] = [k for k in live["queued"] if k not in ids]
    for key, prompt in list(live["prompts"].items()):
        if not set(ids).intersection(prompt["ids"]):
            continue
        del live["prompts"][key]
        remaining = [k for k in prompt["ids"] if k not in ids]
        if remaining and stamp < prompt["expires"]:
            _prompt(live, prompt["kind"], stamp, remaining)


def _welcome(live: dict, ids: list, events: list) -> None:
    """Build a new public payload; never forward a guest record."""
    speakers = []
    generic = 0
    for key in ids:
        guest = live["guests"][key]
        if guest["status"] != "here" or key in live["welcomed"]:
            continue
        live["welcomed"].append(key)
        if guest["on_air"]:
            speakers.append({k: guest[k] for k in ("name", "pronunciation", "line")})
        else:
            generic += 1
    if speakers or generic:
        events.append({"kind": "welcome", "guests": speakers, "generic": generic})


def _arrive(live: dict, ids: list, stamp: int) -> list:
    guests = live["guests"]
    _withdraw(live, ids, stamp)
    live["undo_guest"] = {k: guests[k]["status"] for k in ids}
    first = [k for k in ids if guests[k]["status"] == "expected" and k not in live["welcomed"]]
    for key in ids:
        guests[key]["status"] = "here"
    return first


def _attendance_command(live: dict, cmd: dict, stamp: int) -> None:
    if cmd.get("session") != live["session"]:
        raise Conflict("That party has ended.")
    op = cmd["op"]
    guests = live["guests"]
    if op == "suggest":
        ids = [k for k, g in guests.items()
               if g["source"] and g["source"] == cmd.get("source")
               and g["status"] == "expected" and k not in live["welcomed"]
               and live["hinted"].get(k, 0) <= stamp]
        if ids:
            for key in ids:
                live["hinted"][key] = stamp + PROMPT_LIFE
            _prompt(live, "suggestion", stamp, ids)
        return
    if op == "undo_guest":
        if not (undo := live.pop("undo_guest", None)):
            raise Conflict("No attendance change to undo.")
        _withdraw(live, list(undo), stamp)
        for key, status in undo.items():
            if status is None:
                del guests[key]
            else:
                guests[key]["status"] = status
        return
    if op == "walk_in":
        if len(guests) >= 200:
            raise ValueError("The guest list is full.")
        key = uuid4().hex
        guests[key] = {"id": key, **_guest({"name": cmd.get("name")}), "status": "here"}
        live["undo_guest"] = {key: None}
        _prompt(live, "arrival", stamp, [key])
        return
    ids = cmd.get("ids")
    if not (isinstance(ids, list) and 0 < len(ids) <= len(guests)
            and all(isinstance(k, str) and k in guests for k in ids)
            and len(set(ids)) == len(ids)):
        raise ValueError("Select guests from tonight’s list.")
    if op == "cancel_welcome":
        if not all(k in live["queued"] for k in ids):
            raise Conflict("Already handled.")
        _withdraw(live, ids, stamp)
    elif op == "leave":
        if any(guests[k]["status"] != "here" for k in ids):
            raise Conflict("Check who is here first.")
        _withdraw(live, ids, stamp)
        live["undo_guest"] = dict.fromkeys(ids, "here")
        for key in ids:
            guests[key]["status"] = "left"
    else:
        if any(guests[k]["status"] == "here" for k in ids):
            raise Conflict("Already checked in.")
        if first := _arrive(live, ids, stamp):
            _prompt(live, "arrival", stamp, first)


def choices(prompt: dict) -> dict:
    """The same choices are offered in the panel and on the phones."""
    if prompt.get("cue"):
        return {"hold": "Hold", "go": "Go now", "skip": "Skip"}
    if not prompt["ids"]:
        return {"finish": "Finish", "extend": "+10 min", "keep": "Keep playing"}
    options = {"now": "Welcome now"}
    if prompt["activity"]:
        options["later"] = "After this activity"
    options["quiet"] = "Quiet check-in"
    if prompt["kind"] == "suggestion":
        options["dismiss"] = "Dismiss"
    return options


def pace_hint(state: dict, stamp: int) -> str:
    """Estimate the time until the next fixed moment, including handovers."""
    live = state["live"]
    upcoming = next((m for m in live["moments"] if m["status"] == "pending"), None)
    must = [a for a in live["activities"] if live["status"][a["id"]] == "must"]
    if not upcoming or not must:
        return ""
    current = live["current"]
    start = max(stamp, (current or {}).get("due") or stamp)
    gap = state["plans"][live["plan"]]["defaults"]["gap"]
    available = (upcoming["at"] - start) // 60 - gap * (len(must) - int(not current))
    duration = "short" if live["pace"] == "short" else "minutes"
    if sum(a[duration] for a in must) <= available:
        return ""
    if duration == "minutes" and sum(a["short"] for a in must) <= available:
        return "Must-play games run past the next moment. Try Short pace."
    return "Even Short pace is tight. Consider moving a game after the next moment."


def _answer(live: dict, cmd: dict, now: datetime, events: list) -> None:
    stamp = int(now.timestamp())
    key, choice = cmd.get("prompt"), cmd.get("choice")
    prompt = live["prompts"].get(key) if isinstance(key, str) else None
    if (not prompt or stamp >= prompt["expires"]
            or cmd.get("session") != live["session"] or prompt["session"] != live["session"]
            or cmd.get("activity", "") != prompt["activity"]
            or (not prompt.get("cue") and prompt["activity"] != _playing(live))
            or not isinstance(choice, str) or choice not in choices(prompt)):
        raise Conflict("Already handled or expired. Check the current party.")
    del live["prompts"][key]
    if prompt.get("cue"):
        programmes.command(live, {**cmd, "cue": prompt["cue"], "action": choice}, now, events, _next_time)
        return
    if not (ids := prompt["ids"]):
        _activity(live, {"op": choice}, stamp, events)
        return
    if choice == "dismiss":
        return
    if prompt["kind"] == "suggestion":
        ids = _arrive(live, ids, stamp)
    if choice == "now":
        _welcome(live, ids, events)
    elif choice == "later":
        live["queued"].extend(ids)


def _tick(live: dict, stamp: int, events: list) -> None:
    """Persist outcomes before announcing. Never replay stale scheduled cues."""
    for key, prompt in list(live["prompts"].items()):
        if stamp >= prompt["expires"]:
            del live["prompts"][key]
        elif not prompt.get("cue") and prompt["activity"] != _playing(live):
            del live["prompts"][key]
            if prompt["ids"]:
                _prompt(live, prompt["kind"], stamp, prompt["ids"])
        elif stamp >= prompt["send_at"]:
            prompt["ready"] = True
    for moment in live["moments"]:
        if "trigger" in moment:
            programmes.tick(live, moment, stamp, events)
            continue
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
        _prompt(live, "time_up", stamp)
        events.append({"kind": "time_up", "name": current["name"]})
    elif left <= WARNING and not current["warned"]:
        current["warned"] = True
        _prompt(live, "warning", stamp)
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


def _activity(live: dict, cmd: dict, stamp: int, events: list, banks=None) -> None:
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

    live["prompts"] = {k: p for k, p in live["prompts"].items() if p["ids"] or p.get("cue")}
    if op == "extend":
        current.update(due=max(stamp, current["due"] or 0) + 600, warned=False, over=False)
        return
    if op == "keep":
        current.update(due=None, warned=True, over=False)
        return
    live.pop("undo", None)
    if current:
        status = "skipped" if op == "skip" else "done"
        programmes.activity_ended(live, current["id"], status == "skipped")
        if "game" in current and status == "done":
            games.finish(live, current)
        live["status"][current["id"]] = status
        events.append({"kind": "activity_" + status, "name": current["name"]})
        live["current"] = None
        _welcome(live, live["queued"], events)
        live["queued"] = []
    if op == "play":
        duration = row["short" if live["pace"] == "short" else "minutes"] * 60
        live["current"] = {
            "id": key, "name": row["name"], "started": stamp,
            "due": stamp + duration, "warned": duration <= WARNING, "over": False,
        }
        live["status"][key] = "playing"
        if "game" in row:
            games.start(live, row["game"], banks)
        events.append({"kind": "activity_started", "name": row["name"]})


def transition(state: dict, cmd: dict | None, now: datetime) -> tuple[dict, list]:
    """Apply one host command or clock wakeup to an isolated candidate."""
    if now.tzinfo is None:
        raise ValueError("A local timezone is required.")
    # A decision has its own single-use revision, independent of unrelated edits.
    if cmd is not None and cmd.get("op") != "answer" and (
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
        if op == "answer":
            if not live:
                raise Conflict("Already handled. That party has ended.")
            _answer(live, cmd, now, events)
        elif live:
            if op == "end":
                events.append({"kind": "party_ended"})
                candidate["live"] = None
            elif op in GUEST_OPS:
                _attendance_command(live, cmd, stamp)
            elif op == "cue":
                programmes.command(live, cmd, now, events, _next_time)
            elif op in ("edit_tonight", "undo_lineup"):
                _edit_tonight(live, cmd)
                games.validate(live["activities"], candidate.get("banks", {}))
                programmes.validate({**plans[live["plan"]], "activities": live["activities"]},
                                    candidate.get("rooms", {}))
            elif op == "game":
                games.command(live, cmd, stamp)
            elif op == "save_as":
                if cmd.get("session") != live["session"]:
                    raise Conflict("That party has ended.")
                positions = {a["id"]: i for i, a in enumerate(live["activities"])}
                _save(plans, {
                    **plans[live["plan"]], "name": cmd.get("name"),
                    "moments": [{**m, "index": positions.get(m.get("activity"))}
                                for m in plans[live["plan"]]["moments"]],
                    "activities": [
                        {**row, "id": None} for row in live["activities"]
                    ],
                })
            else:
                _activity(live, cmd, stamp, events, candidate.get("banks", {}))
        else:
            key = cmd.get("id")
            if key is not None and (not isinstance(key, str) or key not in plans):
                raise ValueError("Unknown party.")
            if op == "save":
                plan = _save(plans, cmd, key)
                games.validate(plan["activities"], candidate.get("banks", {}))
                programmes.validate(plan, candidate.get("rooms", {}))
            elif op == "delete" and key:
                del plans[key]
            elif op == "start" and key:
                live = candidate["live"] = _start(key, plans[key], now, cmd.get("pace", "normal"))
                if "schedule" in cmd and cmd["schedule"] != {
                    m["id"]: m["at"] for m in live["moments"] if m["at"]
                }:
                    raise Conflict("The schedule changed. Check the start date again.")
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
