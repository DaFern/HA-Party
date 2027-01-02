"""One-shot programmes. Persist phase changes before issuing any output."""

from re import fullmatch
from uuid import uuid4


def text(value, limit=64):
    if not isinstance(value, str) or not value.isprintable() or len(value) > limit:
        raise ValueError(f"Use up to {limit} printable characters.")
    return value.strip()


def number(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Choose a whole number from {low} to {high}.")
    return value


def effects(row):
    result = {}
    for key, limit in (("look", 64), ("message", 160)):
        if value := text(row.get(key, ""), limit):
            result[key] = value
    if row.get("question") is True:
        result["question"] = True
    if "look" in result:
        for field in ("omit_lights", "omit_inputs"):
            if row.get(field) is True:
                result[field] = True
    return result


def moment(row, name, activities, inputs):
    trigger = row.get("trigger", "clock")
    clock = row.get("time", "") if trigger == "clock" else ""
    if trigger not in ("clock", "tap", "start", "finish"):
        raise ValueError("Choose when to run this moment.")
    if trigger == "clock" and not fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", text(clock)):
        raise ValueError("Set each moment’s time in 24-hour format.")
    result = {"name": name, "time": clock.strip()}
    if "trigger" not in row:  # Original simple event, including its minute grace period.
        return result
    if trigger in ("start", "finish"):
        index = row.get("index")
        if index is None:
            index = next((i for i, a in enumerate(inputs)
                          if a.get("id") and a["id"] == row.get("activity")), -1)
        result["activity"] = activities[number(index, 0, len(activities) - 1)]["id"]
    auto = trigger != "tap" and row.get("auto") is True
    result.update(trigger=trigger, auto=auto, speak=row.get("speak") is True,
                  duration=number(row.get("duration", 30), 0, 3600),
                  remind=number(row.get("remind", 0), 0, 120) if clock else 0,
                  display=number(row.get("display", 0), 0, 120) if clock and auto else 0,
                  audio=number(row.get("audio", 0), 0, 50) if clock and auto else 0,
                  **effects(row))
    result.pop("question", None)
    if not result["speak"]:
        result["audio"] = 0
    if clock and auto and result.get("look") and not result.get("omit_inputs"):
        result["route"] = number(row.get("route", 0), 0, 120)
    return result


def validate(plan, rooms):
    for row in [plan, *plan["activities"], *plan["moments"]]:
        if row.get("look") and row["look"] not in rooms.get("looks", {}):
            raise ValueError(f"Choose a mapped look for {row['name']}.")
    for m in plan["moments"]:
        if m.get("activity") and not any(a["id"] == m["activity"] for a in plan["activities"]):
            raise ValueError("Keep activities linked to a special moment.")


def lead(m):
    return max(m.get("audio", 0), m.get("display", 0) + m.get("route", 0))


def deadlines(m):
    if m["status"] == "running" and m.get("until"):
        yield m["until"]
    if m["status"] != "pending":
        return
    yield m["at"]
    if m.get("route") and not m.get("routing"):
        yield m["at"] - m["display"] - m["route"]
    for field, flag, scale in (("remind", "notified", 60), ("display", "showing", 1),
                               ("audio", "spoken", 1)):
        if m.get(field) and not m.get(flag):
            yield m["at"] - m[field] * scale


def _clear(live, m):
    live["prompts"] = {k: p for k, p in live["prompts"].items() if p.get("cue") != m["id"]}
    m["showing"] = False
    m["routing"] = False


def activity_ended(live, activity, skipped):
    for m in live["moments"]:
        if m.get("activity") != activity or m.get("trigger") not in ("start", "finish"):
            continue
        if m["status"] == "running":
            m["status"] = "stopped"
        elif (skipped or m["trigger"] == "start") and m["status"] in ("waiting", "ready"):
            _clear(live, m)
            m["status"] = "skipped"


def _prompt(live, m, now, label):
    _clear(live, m)
    key = uuid4().hex
    live["prompts"][key] = {
        "id": key, "kind": "cue", "cue": m["id"], "label": label + " · " + m["name"],
        "session": live["session"], "activity": None, "ids": [], "ready": True,
        "send_at": now, "expires": m["at"] if m["status"] == "pending" else now + 600,
    }


def _run(live, m, now, events):
    for other in live["moments"]:
        if other["status"] == "running":
            other["status"] = "stopped"
    _clear(live, m)
    m.update(status="running", began=now, until=now + m["duration"] if m["duration"] else None)
    events.append({"kind": "moment", "name": m["name"], "at": now, "cue": m["id"]})
    m["spoken"] = m["speak"]


def command(live, cmd, now, events, next_time):
    m = next((m for m in live["moments"] if m.get("id") == cmd.get("cue") and "trigger" in m), None)
    if not m or live["session"] != cmd.get("session"):
        raise ValueError("Check the current party and moment.")
    action = cmd.get("action")
    stamp = int(now.timestamp())
    if m["status"] == "running" and action == "stop":
        m["status"] = "stopped"
    elif m["status"] in ("pending", "ready", "held", "waiting", "missed"):
        _clear(live, m)
        if action == "go" and m["status"] != "missed":
            _run(live, m, stamp, events)
        elif action in ("hold", "skip") and m["status"] != "missed":
            m["status"] = "held" if action == "hold" else "skipped"
        elif action == "reschedule":
            clock = text(cmd.get("time"))
            if not fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock):
                raise ValueError("Use HH:MM.")
            at = next_time(now, clock)
            if cmd.get("at", at) != at:
                raise ValueError("The date changed. Check the new time again.")
            if at - stamp <= lead(m):
                raise ValueError("Choose a future time with room for the lead-in.")
            m.update(trigger="clock", time=clock, at=at, status="pending", notified=False)
            live["moments"].sort(key=lambda row: row["at"] or float("inf"))
        else:
            raise ValueError("Choose a new time for a missed moment.")
        # A lead-in queued behind other speech hasn't played yet. Cancel that
        # request, but let the next Go or new deadline request it again.
        if action in ("hold", "reschedule") and any(
            item.get("programme") == m["id"] for item in live.get("radio", {}).get("queue", [])
        ):
            m["spoken"] = False
    else:
        raise ValueError("That moment has finished.")


def tick(live, m, now, events):
    status = m["status"]
    if status == "running" and m["until"] and now >= m["until"]:
        m["status"] = "fired"
    if status == "waiting":
        kind = "activity_started" if m["trigger"] == "start" else "activity_done"
        name = next((r["name"] for r in live["activities"] if r["id"] == m["activity"]), None)
        if not any(e["kind"] == kind and e["name"] == name for e in events):
            return
    elif status == "pending":
        left = m["at"] - now
        if left < -1 or (m["auto"] and any(
            m[field] and not m.get(flag) and left < m[field] - 1
            for field, flag in (("audio", "spoken"), ("display", "showing"))
        )):
            _clear(live, m)
            m["status"] = "missed"
            return
        if left > 0:
            if not m.get("notified") and left <= m["remind"] * 60:
                _prompt(live, m, now, "Coming up")
                m["notified"] = True
            if left <= m["display"]:
                m["showing"] = True
            if m.get("route") and left <= m["display"] + m["route"]:
                m["routing"] = True
            if left <= m["audio"] and not m.get("spoken"):
                m["spoken"] = True
            return
    else:
        return
    if m["auto"]:
        _run(live, m, now, events)
    else:
        m["status"] = "ready"
        _prompt(live, m, now, "Ready?")


def recover(live, now):
    """Never catch up a missed finale or replay a queued one-shot recording."""
    if not live:
        return
    for m in live["moments"]:
        if "trigger" not in m:
            continue
        if m["status"] == "pending" and now >= m["at"] - lead(m):
            _clear(live, m)
            m["status"] = "missed"
        if m["status"] == "running":
            m["status"] = "stopped"
    if radio := live.get("radio"):
        radio["queue"] = [i for i in radio["queue"] if not i.get("programme")]
        if (radio["speaking"] or {}).get("programme"):
            radio["speaking"] = None


def screen(state, now):
    """Independent allow-list. Even a revealed answer never reaches this view."""
    if not (live := state["live"]):
        return {}
    for m in live["moments"]:
        if m.get("showing") and m["at"] > now:
            return {"until": m["at"], "now": now}
    for m in live["moments"]:
        if m["status"] == "running" and m.get("message"):
            return {"text": m["message"]}
    active = live["current"] or {}
    row = next((r for r in live["activities"] if r["id"] == active.get("id")), {})
    game = active.get("game", {})
    if row.get("question") and game.get("phase") in ("asking", "paused", "revealed"):
        if game["config"]["kind"] == "music":
            return {"text": "Listen carefully"}
        item = state["banks"][game["config"]["bank"]]["items"][game["order"][game["index"]]]
        return {"text": item["question"]}
    return {"text": row["message"]} if row.get("message") else {}
