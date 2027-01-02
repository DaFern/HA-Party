"""Admin imports and anonymous current-question audio, outside panel snapshots."""

import json
import wave
from base64 import b64decode
from copy import deepcopy
from io import BytesIO
from uuid import uuid4

from . import games, studio
from .director import Conflict


def catalogue(state):
    return {key: {"name": bank["name"], "kind": bank["kind"], "count": len(bank["items"]),
                  "clips": sum("clip" in row for row in bank["items"])}
            for key, bank in state.get("banks", {}).items()}


def assets(state):
    return {row["clip"] for bank in state.get("banks", {}).values()
            for row in bank["items"] if "clip" in row}


def parse(source):
    if not isinstance(source, str) or len(source) > 250_000:
        raise ValueError("Choose a JSON pack up to 250 KB.")
    try:
        pack = json.loads(source)
    except (ValueError, RecursionError):
        raise ValueError("Check the JSON file format.") from None
    if not isinstance(pack, dict) or pack.get("kind") not in ("quiz", "music"):
        raise ValueError("Choose a quiz or music pack.")
    name = studio.text(pack.get("name"), 64, required=True)
    items = pack.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 200:
        raise ValueError("Include 1–200 items.")
    fields = ("question", "answer") if pack["kind"] == "quiz" else ("artist", "title")
    rows = []
    for index, row in enumerate(items, 1):
        if not isinstance(row, dict) or set(row) != set(fields):
            raise ValueError(f"Check the fields of item {index}: {', '.join(fields)}.")
        rows.append({k: studio.text(row[k], required=True) for k in fields})
    return {"name": name, "kind": pack["kind"], "items": rows}


def anonymous(data):
    """Rebuild a PCM container from frames only. Drop tags, artwork and filenames."""
    if not isinstance(data, str) or len(data) > 2_000_000:
        raise ValueError("Choose a PCM WAV up to 1.5 MB.")
    try:
        output = BytesIO()
        with wave.open(BytesIO(b64decode(data, validate=True)), "rb") as reader:
            channels, width, rate, count, _, _ = reader.getparams()
            if (channels not in (1, 2) or width != 2 or not 8000 <= rate <= 48000
                    or not 0 < count <= rate * 30):
                raise ValueError
            frames = reader.readframes(count)
            if len(frames) != count * channels * width:
                raise ValueError
        with wave.open(output, "wb") as writer:
            writer.setparams((channels, width, rate, 0, "NONE", "not compressed"))
            writer.writeframes(frames)
        return studio.audio(output.getvalue())
    except (EOFError, ValueError, wave.Error, OSError, OverflowError):
        raise ValueError("Use a complete 16-bit PCM WAV, mono or stereo, up to 30 seconds and 1.5 MB.") from None


async def readiness(host, bank):
    missing = []
    if bank["kind"] == "music":
        for index, row in enumerate(bank["items"], 1):
            try:
                clip = await host.recordings.read(row["clip"])
                await host.hass.async_add_executor_job(anonymous, clip["data"])
            except (KeyError, TypeError, ValueError, OSError):
                missing.append(index)
    return {"missing": missing, "count": len(bank["items"])}


def _guard(host, user, cmd):
    if not user.is_admin or not user.is_active:
        raise PermissionError
    if host.closed or cmd.get("revision") != host.state["revision"]:
        raise Conflict("Party changed. Check the latest controls.")


async def manage(host, user, cmd):
    """Each file is an independently verified save. No edits during a party."""
    async with host.lock:
        _guard(host, user, cmd)
        if host.state["live"]:
            raise Conflict("Finish the party before editing packs.")
        candidate = deepcopy(host.state)
        banks = candidate.setdefault("banks", {})
        op, key = cmd.get("op"), cmd.get("bank")
        if op == "import":
            bank = await host.hass.async_add_executor_job(parse, cmd.get("source"))
            if len(banks) >= 32 or any(b["name"].casefold() == bank["name"].casefold()
                                       for b in banks.values()):
                raise ValueError("Use a unique pack name. Up to 32 packs can be stored.")
            key = uuid4().hex
            banks[key] = bank
        elif not isinstance(key, str) or key not in banks:
            raise ValueError("Choose a private pack.")
        elif op == "check":
            return await readiness(host, banks[key])
        elif op == "remove":
            if any(row.get("game", {}).get("bank") == key
                   for plan in candidate["plans"].values() for row in plan["activities"]):
                raise ValueError("Detach the pack from saved parties first.")
            del banks[key]
        elif op == "upload":
            bank, number = banks[key], cmd.get("number")
            if (bank["kind"] != "music" or type(number) is not int
                    or not 1 <= number <= len(bank["items"])):
                raise ValueError("Choose a numbered WAV matching this music pack.")
            clip = await host.hass.async_add_executor_job(anonymous, cmd.get("data"))
            take = uuid4().hex
            await host.recordings.store(take).async_save(clip)
            if await host.recordings.read(take) != clip:
                raise OSError("Could not verify excerpt")
            bank["items"][number - 1]["clip"] = take
        else:
            raise ValueError("Unknown library action.")
        candidate["revision"] += 1
        await host.commit(candidate, [])
        return {"bank": key, "revision": candidate["revision"]}


async def excerpt(host, user, cmd):
    """Resolve the active item server-side; the caller cannot supply a media ID."""
    _guard(host, user, cmd)

    def current():
        live = host.state["live"]
        active = live and live["current"]
        game = active and active.get("game")
        return (not host.closed and user.is_admin and user.is_active and game
                and game["config"]["kind"] == "music" and game["phase"] == "asking"
                and live["session"] == cmd.get("session") and active["id"] == cmd.get("activity")
                and game["question"] == cmd.get("question"))

    if not current() or host.excerpt_lock.locked():
        raise Conflict("Check the current question and wait for playback.")
    async with host.excerpt_lock:
        row = games.item(host.state, host.state["live"]["current"]["game"])
        try:
            clip = await host.recordings.read(row["clip"])
            clip = await host.hass.async_add_executor_job(anonymous, clip["data"])
        except (KeyError, TypeError, ValueError, OSError):
            raise ValueError("Clip unavailable. Skip this question.") from None
        if not current():
            raise Conflict("This question has changed.")
        if cmd.get("output") == "browser":
            return clip
        if cmd.get("output") != "rooms" or not host.music.run:
            raise ValueError("Choose this device or connected party speakers.")
        try:
            await host.music.activity_clip(cmd["session"], cmd["activity"], clip, current)
        except Exception:  # noqa: BLE001 - keep media and provider details private
            raise ValueError("Check paused music and speakers, play here or skip this question.") from None
        return {}
