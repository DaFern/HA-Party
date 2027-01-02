"""Private, per-plan cue sheets and recording storage. No player services."""

import asyncio
from base64 import b64decode, b64encode
from copy import deepcopy
from re import fullmatch
from uuid import uuid4

from homeassistant.components import tts
from homeassistant.helpers.storage import Store

from . import radio
from .director import Conflict

SAMPLE = "You're listening to the party show. One more round, then it's time for cake."
PERSONALITIES = {
    "warm": "Warm radio host, relaxed and conversational.",
    "dry": "Deadpan quizmaster, understated and precise, with a beat before the punchline.",
    "late": "Late-night British radio presenter, dry sarcasm and deliberate comic timing.",
}
DEFAULT = {
    "mode": "off", "show": "Party FM", "presenter": "", "personality": "warm", "chatter": "normal",
    "engine": "", "voice": "", "language": "", "style": "", "rules": "",
    "avoid": "", "pronunciation": "", "joke": "", "callback": "", "source": "",
    "quiet": [],
}
MAX_AUDIO = 1_500_000
MAX_TAKES = 6


def text(value, limit=400, *, required=False):
    if (not isinstance(value, str) or not value.isprintable()
            or len(value) > limit or (required and not value.strip())):
        raise ValueError(f"Use printable text up to {limit} characters.")
    return value.strip()


def profile(data, plan):
    if not isinstance(data, dict) or not data:
        raise ValueError("Choose presenter settings.")
    result = {k: text(data.get(k, v)) for k, v in DEFAULT.items() if k != "quiet"}
    quiet = data.get("quiet", [])
    if (not isinstance(quiet, list) or len(quiet) > len(plan["activities"])
            or not all(k in [a["id"] for a in plan["activities"]] for k in quiet)):
        raise ValueError("Choose quiet activities from this plan.")
    result["quiet"] = quiet
    if (result["mode"] not in ("off", "announcements", "radio")
            or result["chatter"] not in ("essentials", "normal", "lively")
            or result["personality"] not in PERSONALITIES or not result["show"]
            or len(result["show"]) > 64 or len(result["presenter"]) > 64):
        raise ValueError("Check the show name, personality, mode and chatter.")
    for field, domain in (("engine", "tts"), ("source", "media_player")):
        if result[field] and not fullmatch(domain + r"\.[a-z0-9_]+", result[field]):
            raise ValueError(f"Choose a {domain} entity.")
    if result["callback"] and not result["joke"]:
        raise ValueError("Add the running joke before its callback.")
    return result


def proposals(plan, config):
    """Only explicitly public fields enter the proposed spoken copy."""
    show = config["show"]
    intro = f" I'm {config['presenter']}." if config["presenter"] else ""
    dry = config["personality"] != "warm"
    yield "opening", "Opening", show, (
        f"Welcome to {show}.{intro} We've checked the microphone. Standards remain unconfirmed."
        if dry else f"Welcome to {show}!{intro} Lovely to have you here. Let's get started."
    )
    yield "welcome", "Welcome", "Any arrival", "Welcome to the party! Come on in."
    for guest in plan["guests"]:
        if guest["on_air"]:
            name = guest["pronunciation"] or guest["name"]
            yield "guest-" + guest["id"], "Welcome", guest["name"], (
                guest["line"] or f"Welcome, {name}! Make yourself at home."
            )
    for activity in plan["activities"]:
        name = activity["name"]
        yield "game-" + activity["id"], "Handover", name, (
            f"Next up, {name}. Try to look like you know the rules."
            if dry else f"Gather round, everyone. It's time for {name}!"
        )
    yield "tie", "Game reaction", "Tie confirmed", (
        "A tie. How very diplomatic. Time for a decider."
        if dry else "It's a tie! Let's settle this with a tiebreaker."
    )
    yield "done", "Game reaction", "Activity finished", "That's a wrap. Thanks for playing!"
    for key, label in (("joke", "Running joke"), ("callback", "Callback")):
        if config[key]:
            yield key, "Free-play link", label, config[key]
    yield "link", "Free-play link", "Station ID", f"You're listening to {show}. Enjoy the music!"
    yield "link2", "Free-play link", "Requests", "Got a favourite? Put in a request."
    for moment in plan["moments"]:
        if not moment.get("speak", True):
            continue
        yield "moment-" + moment["id"], "Special moment", (
            f"{moment['time'] or moment.get('trigger')} · {moment['name']}"
        ), f"Everyone, it's time for {moment['name']}!"
    yield "closing", "Closing", "Sign off", f"Thanks for joining us on {show}. Have a lovely night!"


def reconcile(plan, old, config):
    """Keep unaffected work. A changed brief requires a fresh approval."""
    cards = {}
    for key, group, label, suggested in proposals(plan, config):
        previous = old.get("cards", {}).get(key)
        card = {"group": group, "label": label, "suggested": suggested,
                "text": suggested, "takes": [], "approved": None, "published": None}
        if previous:
            card["takes"] = previous["takes"]
            if previous["suggested"] == suggested and previous["label"] == label:
                card = previous
            elif card["takes"]:
                card["review"] = True
        cards[key] = card
    # Muting an optional step is reversible. Keep its existing work privately
    # until the moment itself is removed; radio eligibility follows the plan.
    for moment in plan["moments"]:
        key = "moment-" + moment["id"]
        if key not in cards and (previous := old.get("cards", {}).get(key)):
            cards[key] = previous
    return {"profile": config, "cards": cards}


def sync_plans(before, state, command):
    """Plan settings copy across duplicates; recordings never cross plan boundaries."""
    if not state.get("studios"):
        return
    studios = state.setdefault("studios", {})
    for key in set(studios) - state["plans"].keys():
        del studios[key]
    for key, plan in state["plans"].items():
        if before["plans"].get(key) == plan:
            continue
        old = studios.get(key, {})
        source = command.get("copy_from") if command else None
        if command and command.get("op") == "save_as":
            source = before["live"]["plan"]
        if not old and key not in before["plans"] and isinstance(source, str) and source in studios:
            config = deepcopy(studios[source]["profile"])
            quiet = {a["name"] for a in before["plans"][source]["activities"]
                     if a["id"] in config["quiet"]}
            config["quiet"] = [a["id"] for a in plan["activities"] if a["name"] in quiet]
        elif old:
            config = old["profile"]
            config["quiet"] = [a["id"] for a in plan["activities"] if a["id"] in config["quiet"]]
        else:
            continue
        studios[key] = reconcile(plan, old, config)


def get_sheet(state, key):
    if not isinstance(key, str) or key not in state["plans"]:
        raise ValueError("Unknown party.")
    return state.get("studios", {}).get(key) or reconcile(state["plans"][key], {}, DEFAULT.copy())


def card_for(sheet, key):
    if not isinstance(key, str) or key not in sheet["cards"]:
        raise ValueError("Unknown cue.")
    return sheet["cards"][key]


def edit(state, cmd, recording=None):
    """Only called under the workspace lock after checking the revision."""
    key = cmd.get("plan")
    sheet = get_sheet(state, key)
    op = cmd.get("op")
    if op == "profile":
        plan = state["plans"][key]
        sheet = reconcile(plan, sheet, profile(cmd.get("profile"), plan))
    elif op == "publish":
        count = 0
        for card in sheet["cards"].values():
            if card["approved"] and card["approved"] != card["published"]:
                card["published"] = card["approved"]
                count += 1
        if not count:
            raise ValueError("Approve a new take first.")
    else:
        card = card_for(sheet, cmd.get("cue"))
        if op == "script":
            script = text(cmd.get("text"), required=True)
            if script != card["text"]:
                card.update(text=script, approved=None, review=True)
        elif op == "approve":
            take = next((t for t in card["takes"] if t["id"] == cmd.get("take")), None)
            if not take or take["text"] != card["text"] or take["brief"] != card["suggested"]:
                raise ValueError("Choose a recording for the current script.")
            card["approved"] = take["id"]
            card.pop("review", None)
        elif op == "discard":
            take = cmd.get("take")
            if take in (card["approved"], card["published"]):
                raise ValueError("Keep the approved and published takes.")
            card["takes"] = [t for t in card["takes"] if t["id"] != take]
        elif op in ("record", "upload") and recording:
            if len(card["takes"]) >= MAX_TAKES:
                raise ValueError("Discard an unused take first.")
            card["takes"].append({**recording, "text": card["text"], "brief": card["suggested"]})
        else:
            raise ValueError("Unsupported studio command.")
    state.setdefault("studios", {})[key] = sheet
    state["revision"] += 1


def assets(state):
    return {take["id"] for sheet in state.get("studios", {}).values()
            for card in sheet["cards"].values() for take in card["takes"]}


def engine_for(hass, config):
    key = config["engine"]
    if (not key or not (entity := hass.states.get(key)) or entity.state == "unavailable"
            or not (engine := tts.get_engine_instance(hass, key))):
        raise ValueError("Choose an available Home Assistant TTS engine or upload a recording.")
    return engine


def provider(hass, config):
    engine = engine_for(hass, config)
    lang = config["language"] or engine.default_language
    if lang not in engine.supported_languages:
        raise ValueError("Choose a supported language.")
    supported = engine.supported_options or []
    voices = engine.async_get_supported_voices(lang) if "voice" in supported else []
    return {"language": lang, "languages": list(engine.supported_languages),
            "voices": {v.voice_id: v.name for v in voices or []},
            "voice": "voice" in supported, "style": "style" in supported}


def request(hass, config, script):
    """Exact provider-facing text and explicitly requested provider options."""
    info = provider(hass, config)
    options = {k: v for k, v in (engine_for(hass, config).default_options or {}).items()
               if k in ("voice", "style") and info[k]}
    if config["voice"]:
        if not info["voice"] or (info["voices"] and config["voice"] not in info["voices"]):
            raise ValueError("Select a voice supported by this engine and language.")
        options["voice"] = config["voice"]
    if info["style"]:
        options["style"] = " ".join(filter(None, [
            PERSONALITIES[config["personality"]], config["style"], config["pronunciation"],
        ]))
    return {"engine": config["engine"], "language": info["language"],
            "options": options, "text": text(script, required=True)}


def audio(raw):
    if not raw or len(raw) > MAX_AUDIO:
        raise ValueError("Use an audio recording of up to 1.5 MB.")
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        mime = "audio/wav"
    elif raw[:3] == b"ID3" or (len(raw) > 2 and raw[0] == 255 and raw[1] & 224 == 224):
        mime = "audio/mpeg"
    elif raw[:4] == b"OggS":
        mime = "audio/ogg"
    else:
        raise ValueError("Use MP3, Ogg or WAV audio.")
    return {"mime": mime, "data": b64encode(raw).decode("ascii")}


async def render(hass, spec):
    """Request fresh audio directly, without public URLs or shared TTS cache."""
    engine = engine_for(hass, spec)

    async def message():
        yield spec["text"]

    options = {k: v for k, v in (engine.default_options or {}).items()
               if k not in ("voice", "style")}
    options.update(spec["options"])
    try:
        async with asyncio.timeout(90):
            stream = await engine.async_stream_tts_audio(
                tts.TTSAudioRequest(spec["language"], options, message())
            )
            raw = bytearray()
            async for chunk in stream.data_gen:
                raw.extend(chunk)
                if len(raw) > MAX_AUDIO:
                    break
    except Exception as err:
        raise ValueError("Generation failed. Check the engine and retry this cue.") from err
    return audio(raw)


class Recordings:
    """Keep audio outside snapshots. Only server-created IDs become Store keys."""

    def __init__(self, hass, entry_id):
        self.hass = hass
        self.prefix = f"ha_party.{entry_id}.take."
        self.lock = asyncio.Lock()
        self.previews = {}

    def remember(self, user, session, clip):
        if len(self.previews) >= 12:
            self.previews.pop(next(iter(self.previews)))
        key = uuid4().hex
        self.previews[key] = (user.id, session, clip)
        self.hass.loop.call_later(120, self.previews.pop, key, None)
        return key

    def store(self, key):
        if not isinstance(key, str) or not fullmatch("[a-f0-9]{32}", key):
            raise ValueError("Invalid take.")
        return Store(self.hass, 1, self.prefix + key, private=True, atomic_writes=True)

    async def read(self, key):
        if not (clip := await self.store(key).async_load()):
            raise ValueError("Recording unavailable. Check the original take.")
        return clip

    async def remove(self, keys):
        for key in keys:
            await self.store(key).async_remove()

    async def prepare(self, sheet, cmd):
        card = card_for(sheet, cmd.get("cue"))
        if len(card["takes"]) >= MAX_TAKES:
            raise ValueError("Discard an unused take first.")
        config = sheet["profile"]
        if cmd["op"] == "upload":
            encoded = cmd.get("data")
            if not isinstance(encoded, str) or len(encoded) > MAX_AUDIO * 4 // 3:
                raise ValueError("Choose a recording under 1.5 MB.")
            clip = audio(b64decode(encoded, validate=True))
            label = "Upload"
        else:
            spec = request(self.hass, config, card["text"])
            if spec != cmd.get("reviewed"):
                raise Conflict("Review the latest voice, directions and script before recording.")
            clip = await render(self.hass, spec)
            label = f"{config['engine']} · {config['voice'] or 'Default'}"
        return {"id": uuid4().hex, "label": label}, clip


def check(host, user, cmd):
    if not user.is_admin or not user.is_active:
        raise PermissionError
    if host.closed or cmd.get("revision") != host.state["revision"]:
        raise Conflict("Party updated. Reopen the studio before continuing.")
    return get_sheet(host.state, cmd.get("plan"))


async def handle(host, user, cmd):
    """Private requests never pass through the party event or snapshot projection."""
    library = host.recordings
    op = cmd.get("op")
    sheet = check(host, user, cmd)
    config = sheet["profile"]
    live = host.state["live"]
    if live:
        if (op not in ("quote", "audition") or cmd.get("session") != live["session"]
                or cmd["plan"] != live["plan"] or not radio.studio_for(host.state)):
            raise Conflict("Finish the party before editing recordings.")
        script = text(cmd.get("text"), required=True)
    else:
        script = SAMPLE
        if op == "open":
            return {"sheet": sheet, "revision": host.state["revision"]}
        if op == "listen":
            card = card_for(sheet, cmd.get("cue"))
            if not any(t["id"] == cmd.get("take") for t in card["takes"]):
                raise ValueError("Unknown recording.")
            clip = await library.read(cmd["take"])
            check(host, user, cmd)
            return clip
        if op in ("provider", "quote", "audition"):
            config = profile(cmd.get("profile", config), host.state["plans"][cmd["plan"]])
        if op == "provider":
            return provider(host.hass, config)
        if op == "review":
            keys = cmd.get("cues")
            if not isinstance(keys, list) or not 1 <= len(keys) <= len(sheet["cards"]):
                raise ValueError("Choose cues to prepare.")
            return {key: request(host.hass, config, card_for(sheet, key)["text"])
                    for key in keys}
    if op == "quote":
        return request(host.hass, config, script)
    if library.lock.locked():
        raise Conflict("Another studio operation is in progress.")
    async with library.lock:
        if op == "audition":
            spec = request(host.hass, config, script)
            if cmd.get("reviewed") != spec:
                raise Conflict("Review the sample before generation.")
            clip = await render(host.hass, spec)
            if live:
                if (host.closed or not user.is_active or not user.is_admin or
                        (host.state["live"] or {}).get("session") != live["session"]):
                    raise Conflict("The party ended.")
                return {**clip, "preview": library.remember(user, live["session"], clip)}
            check(host, user, cmd)
            return clip
        recording = None
        if op in ("record", "upload"):
            recording, clip = await library.prepare(sheet, cmd)
        async with host.lock:
            check(host, user, cmd)
            candidate = deepcopy(host.state)
            edit(candidate, cmd, recording)
            if recording:
                key = recording["id"]
                await library.store(key).async_save(clip)
                if await library.read(key) != clip:
                    raise OSError("Could not verify recording")
            await host.commit(candidate, [])
            return {"sheet": candidate["studios"][cmd["plan"]], "revision": candidate["revision"]}
