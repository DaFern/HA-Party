"""Event-driven on-air queue. No synthesis, device access or public audio URLs."""

from uuid import uuid4

from .director import Conflict, activity_sound

LIVE_OPS = ("dj_mode", "dj_skip", "dj_stop", "dj_next", "dj_tie", "dj_close",
            "dj_claim", "dj_done", "dj_boundary", "dj_say")
LINKS = ("joke", "callback", "link", "link2")
LEASE = 55


def output(state):
    live = state["live"]
    return live and state["plans"][live["plan"]].get("music", {}).get("speakers", False)


def source(state):
    if output(state):
        return state["plans"][state["live"]["plan"]]["music"]["target"]
    sheet = studio_for(state)
    return sheet and sheet["profile"]["source"]


def studio_for(state):
    live = state["live"]
    if (live and (sheet := state.get("studios", {}).get(live["plan"]))
            and sheet["profile"]["mode"] != "off"):
        return sheet
    return None


def initial(config):
    return {"mode": "essentials" if config["mode"] == "announcements"
            or config["chatter"] == "essentials" else "on",
            "queue": [], "used": [], "speaking": None, "gap": 0, "notice": "",
            "last_link": 0, "quiet": False, "setup_heard": False}


def valid(live, item, now):
    if item.get("programme") and not any(
        m.get("id") == item["programme"] and m["status"] in ("pending", "running")
        and m["at"] == item["scheduled"]
        for m in live["moments"]
    ):
        return False
    if item["expires"] <= now:
        return False
    if item["guest"]:
        guest = live["guests"].get(item["guest"])
        if not guest or guest["status"] != "here" or not guest["on_air"]:
            return False
    if item.get("present") and not any(
        live["guests"].get(k, {}).get("status") == "here" for k in item["present"]
    ):
        return False
    if item["activity"] and item["activity"] != (live["current"] or {}).get("id"):
        return False
    return not (item["cue"] in (*LINKS, "done", "opening") and live["current"])


def enqueue(live, sheet, cue, now, *, guest=None, activity=None, present=None, direct=False):
    radio = live["radio"]
    if radio["mode"] == "quiet" or radio["quiet"] and not present:
        return
    if cue in LINKS and radio["mode"] != "on":
        return
    if cue in radio["used"] or any(i["cue"] == cue for i in radio["queue"]):
        if cue == "welcome":
            existing = next(i for i in radio["queue"] if i["cue"] == cue)
            existing["present"].extend(present)
        return
    card = sheet["cards"].get(cue)
    if not card or not card["published"]:
        radio["notice"] = "No published take for this cue. Announce it yourself."
        return
    # A normal track can run longer than the freshness window of a timed cue.
    ttl = 300 if (sheet["profile"]["source"] or radio.get("rooms")) and not direct else 60
    item = {"id": uuid4().hex, "cue": cue, "take": card["published"],
            "label": card["label"], "guest": guest, "present": present, "activity": activity,
            "expires": now + (1800 if present else ttl), "direct": direct}
    if direct and cue not in LINKS:
        radio["queue"] = [i for i in radio["queue"] if i["cue"] not in LINKS]
        radio["queue"].insert(0, item)
    elif len(radio["queue"]) < 12:
        radio["queue"].append(item)
    else:
        radio["notice"] = "Announcement queue full. Please welcome the group yourself."


def link(live, sheet, now, *, direct=False):
    radio = live["radio"]
    if (live["current"] or radio["mode"] != "on" or radio["queue"]
            or radio["speaking"] or radio["gap"] > now):
        return
    delay = 90 if sheet["profile"]["chatter"] == "lively" else 240
    if not direct and now - max(live["started"], radio["last_link"]) < delay:
        return
    for key in LINKS:
        if key == "callback" and not radio["setup_heard"]:
            continue
        if key not in radio["used"] and sheet["cards"].get(key, {}).get("published"):
            enqueue(live, sheet, key, now, direct=True)
            return
    if direct:
        radio["notice"] = "No unused published links. Prepare more in the studio."


def update(before, state, events, now):
    """Re-evaluate eligibility on every change, including departures and recovery."""
    if not (sheet := studio_for(state)):
        return
    live = state["live"]
    radio = live.setdefault("radio", initial(sheet["profile"]))
    radio["rooms"] = output(state)
    if radio["gap"] <= now:
        radio["gap"] = 0
    current = (live["current"] or {}).get("id")
    game = (live["current"] or {}).get("game", {})
    radio["quiet"] = (current in sheet["profile"]["quiet"]
                      or game.get("config", {}).get("kind") == "music")
    if any(i["expires"] <= now and i["cue"] not in LINKS for i in radio["queue"]):
        radio["notice"] = "An announcement expired before playback. Check the running order."
    radio["queue"] = [i for i in radio["queue"] if valid(live, i, now)
                      and (not radio["quiet"] or i["present"])]
    if (playing := radio["speaking"]) and (
        playing["until"] <= now or radio["quiet"] or not valid(live, playing, now)
    ):
        radio["speaking"] = None
        radio["gap"] = now + 3
    if radio["mode"] == "quiet":
        return
    for event in events:
        kind = event["kind"]
        if kind == "party_started":
            enqueue(live, sheet, "opening", now)
        elif kind == "activity_started":
            cue = "game-" + current
            if sheet["cards"].get(cue, {}).get("label") == live["current"]["name"]:
                enqueue(live, sheet, cue, now, activity=current,
                        direct=radio["rooms"] and activity_sound(live) != "keep")
            elif not radio["quiet"]:
                radio["notice"] = "Tonight's activity changed. Introduce it yourself."
        elif kind == "activity_done" and not current and not live["queued"] and not radio["queue"]:
            if not any(e["kind"] == "welcome" for e in events) and radio["mode"] == "on":
                enqueue(live, sheet, "done", now)
        elif kind == "moment" and not event.get("cue"):
            moment = next(m for m in live["moments"]
                          if "trigger" not in m and m["at"] == event["at"] and m["name"] == event["name"])
            if "id" in moment:
                enqueue(live, sheet, "moment-" + moment["id"], now, direct=True)
        elif kind == "welcome":
            old = before["live"]["welcomed"]
            ids = [k for k in live["welcomed"] if k not in old]
            generic = []
            for key in ids:
                cue = "guest-" + key
                if live["guests"][key]["on_air"] and sheet["cards"].get(cue, {}).get("published"):
                    enqueue(live, sheet, cue, now, guest=key, present=[key])
                else:
                    generic.append(key)
            if generic:
                enqueue(live, sheet, "welcome", now, present=generic)
    claimed = {m.get("id") for m in (before["live"] or {}).get("moments", []) if m.get("spoken")}
    for m in live["moments"]:
        if m.get("spoken") and m["id"] not in claimed and m["status"] in ("pending", "running"):
            cue = "moment-" + m["id"]
            enqueue(live, sheet, cue, now, direct=True)
            if radio["queue"] and radio["queue"][0]["cue"] == cue:
                item = radio["queue"][0]
                item["programme"] = m["id"]
                item["scheduled"] = m["at"]
                if m["audio"]:
                    item["expires"] = now + 2


def ready(state, now):
    live = state["live"]
    radio = (live or {}).get("radio")
    if not radio or not radio["queue"] or radio["speaking"] or radio["quiet"]:
        return False
    item = radio["queue"][0]
    return (radio["mode"] != "quiet" and radio["gap"] <= now and valid(live, item, now)
            and (item["direct"] or not source(state)))


def deadlines(state):
    radio = (state["live"] or {}).get("radio")
    if not radio:
        return []
    times = [i["expires"] for i in radio["queue"]]
    if radio["queue"] and radio["gap"]:
        times.append(radio["gap"])
    if radio["speaking"]:
        times.append(radio["speaking"]["until"])
    return times


def command(state, cmd, now):
    live = state["live"]
    sheet = studio_for(state)
    if not sheet or cmd.get("session") != live["session"]:
        raise Conflict("This show is no longer live.")
    radio = live["radio"]
    op = cmd["op"]
    queue = radio["queue"]
    if op == "dj_mode":
        mode = cmd.get("mode")
        if mode not in ("on", "quiet", "essentials"):
            raise ValueError("Choose an on-air mode.")
        if mode == "on" and sheet["profile"]["mode"] != "radio":
            raise ValueError("This plan is announcements only.")
        radio["mode"] = mode
        if mode == "essentials":
            radio["queue"] = [i for i in queue if i["cue"] not in (*LINKS, "done")]
        elif mode == "quiet":
            queue.clear()
            radio.update(speaking=None, notice="", gap=now + 3)
    elif op == "dj_stop":
        radio.update(speaking=None, notice="", gap=now + 3)
    elif op == "dj_skip":
        if queue and queue[0]["id"] == cmd.get("item"):
            skipped = queue.pop(0)
            if skipped["cue"] in LINKS:
                radio["used"].append(skipped["cue"])
    elif op in ("dj_next", "dj_boundary"):
        if queue and radio["gap"] <= now and not radio["quiet"] and not radio["speaking"]:
            queue[0]["direct"] = True
        elif not queue:
            link(live, sheet, now, direct=op == "dj_next")
    elif op == "dj_tie":
        if not live["current"]:
            raise ValueError("Confirm a tie during a game.")
        enqueue(live, sheet, "tie", now, activity=live["current"]["id"], direct=True)
    elif op == "dj_close":
        enqueue(live, sheet, "closing", now, direct=True)
    elif op == "dj_say":
        if not isinstance(cmd.get("preview"), str):
            raise ValueError("Preview this message first.")
        if radio["mode"] == "quiet" or radio["quiet"] or radio["speaking"] or queue:
            raise Conflict("Wait for a gap before speaking.")
        queue.append({"id": uuid4().hex, "cue": "oneoff", "take": cmd["preview"],
                      "label": "One-off message", "guest": None, "present": None,
                      "activity": None, "expires": now + 30, "direct": True})
    elif op == "dj_claim":
        if not ready(state, now) or queue[0]["id"] != cmd.get("item"):
            raise Conflict("Already taken or no longer on air.")
        item = queue.pop(0)
        lease = 90 if output(state) else LEASE
        item.update(until=now + lease, expires=now + lease)
        radio.update(speaking=item, notice="")
        if item["cue"] not in ("welcome", "oneoff"):
            radio["used"].append(item["cue"])
        if item["cue"] in LINKS:
            radio["last_link"] = now
    elif op == "dj_done":
        if not radio["speaking"] or radio["speaking"]["id"] != cmd.get("item"):
            raise Conflict("That take is no longer playing.")
        if radio["speaking"]["cue"] == "joke" and not cmd.get("failed"):
            radio["setup_heard"] = True
        radio.update(speaking=None, gap=now + 3)
        if cmd.get("failed"):
            radio["notice"] = "Playback failed. Announce this cue yourself."
    else:
        raise ValueError("Unknown DJ command.")


def boundary(old, new):
    """Only real playback transitions, not volume or progress updates."""
    if not old or not new or old.state != "playing":
        return False
    if new.state == "idle":
        return True
    if new.state == "playing":
        for field in ("media_content_id", "media_title"):
            a, b = old.attributes.get(field), new.attributes.get(field)
            if a and b:
                return a != b
    return False


def view(state, now):
    sheet = studio_for(state)
    if not sheet:
        return None
    radio = state["live"]["radio"]
    return {
        **{k: radio[k] for k in ("mode", "quiet", "notice")},
        "show": sheet["profile"]["show"], "links": sheet["profile"]["mode"] == "radio",
        "ready": ready(state, now), "rooms": output(state),
        "speaking": (radio["speaking"] or {}).get("id"),
        "next": {k: radio["queue"][0][k] for k in ("id", "label")} if radio["queue"] else None,
    }
