"""Resolve Companion App destinations and deliver shared, single-use prompts."""

import asyncio
import logging
from collections import defaultdict
from uuid import uuid4

from homeassistant.core import EventOrigin
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import PANEL, TITLE
from .director import Conflict, choices, pace_hint

_LOGGER = logging.getLogger(__name__)
ACTION = "HA_PARTY:"


def destinations(hass):
    """Bind to a registration and its account, not a user-supplied service name."""
    targets = {}
    for entry in hass.config_entries.async_loaded_entries("mobile_app"):
        name = entry.data.get("device_name")
        if not name:
            continue
        service = slugify(f"mobile_app_{name}")
        if service in targets:
            targets[service] = None  # Don't guess between identical phone slugs.
        elif hass.services.has_service("notify", service):
            targets[service] = (entry.data.get("user_id"), entry.entry_id)
    return {binding: service for service, binding in targets.items() if binding}


def eligible(user):
    return user and user.is_active and not user.system_generated


async def directory(hass):
    phones = destinations(hass)
    return [{
        "id": user.id, "name": user.name or "Unnamed account",
        "targets": {key: service for (uid, key), service in phones.items() if uid == user.id},
    } for user in await hass.auth.async_get_users() if eligible(user)]


async def configure(hass, state, cmd):
    uid, target, mode = cmd.get("user"), cmd.get("target"), cmd.get("mode")
    if not isinstance(uid, str) or not uid:
        raise ValueError("Choose a host.")
    if mode == "remove" and uid in state["hosts"]:
        del state["hosts"][uid]
        return
    if mode not in ("panel", "important", "all") or not eligible(await hass.auth.async_get_user(uid)):
        raise ValueError("Choose an active host and notification preference.")
    if mode == "panel":
        target = None
    elif not isinstance(target, str) or (uid, target) not in destinations(hass):
        raise ValueError("Choose a Companion App phone registered to this account.")
    state["hosts"][uid] = {"mode": mode, "target": target, "route": uuid4().hex}


def _outbox(state):
    live = state["live"] or {}
    return {
        (uid, host["route"], key): (host, prompt)
        for uid, host in state.get("hosts", {}).items() if host["target"]
        for key, prompt in live.get("prompts", {}).items()
        if prompt["ready"] and (host["mode"] == "all" or prompt["kind"] != "warning")
    }


def _message(state, prompt):
    live = state["live"]
    if prompt.get("cue"):
        text = prompt["label"]
    elif ids := prompt["ids"]:
        guests = [live["guests"][k] for k in ids]
        names = [g["name"] if g["on_air"] else "Guest" for g in guests]
        label = " & ".join(names[:3])
        if len(names) > 3:
            label += f" +{len(names) - 3}"
        text = label + (" — here?" if prompt["kind"] == "suggestion" else " — checked in")
    else:
        left = "Five minutes left" if prompt["kind"] == "warning" else "Time’s up"
        text = f"{left} · {live['current']['name']}"
        if hint := pace_hint(state, int(dt_util.now().timestamp())):
            text += f" · {hint}"
    # Legacy notify renders templates. Never pass through template delimiters.
    return text.replace("{", "(").replace("}", ")")


def _payload(key, message, actions=()):
    url = f"/{PANEL}?decision={key}" if key else f"/{PANEL}"
    return {"title": TITLE, "message": message, "data": {
        "tag": f"ha-party-{key or 'test'}", "url": url, "clickAction": url,
        "group": "ha-party", "push": {"thread-id": "ha-party"},
        "actions": list(actions),
    }}


class Phones:
    """Serialize pushes and clears outside the Director's persistence lock."""

    def __init__(self, host):
        self.host = host
        self.hass = host.hass
        self.locks = defaultdict(asyncio.Lock)
        self.unverified = set()
        self.handled = {}

    async def send(self, uid, settings, payload, ref=None):
        if not eligible(await self.hass.auth.async_get_user(uid)):
            raise ValueError("This host is unavailable.")
        if self.host.closed:
            return
        if ref and payload["data"]["actions"] and ref not in _outbox(self.host.state):
            return
        service = destinations(self.hass).get((uid, settings["target"]))
        if not service:
            raise ValueError("Phone unavailable. Open HA Party instead.")
        async with asyncio.timeout(10):
            await self.hass.services.async_call("notify", service, payload, blocking=True)

    async def test(self, uid):
        if not isinstance(uid, str) or not (settings := self.host.state["hosts"].get(uid)):
            raise ValueError("Save this host first.")
        if not settings["target"]:
            raise ValueError("Choose phone notifications first.")
        try:
            await self.send(uid, settings, _payload("", "Test prompt · Open HA Party to respond.", [
                {"action": "URI", "title": "Open panel", "uri": f"/{PANEL}"},
            ]))
        except Exception as err:
            raise ValueError("Could not send the test. Check the phone registration.") from err

    def changed(self, previous):
        before, after = _outbox(previous), _outbox(self.host.state)
        removed = before.keys() - after.keys()
        self.unverified.difference_update(removed)
        for ref in removed:
            self.handled[ref] = before[ref][0]
        while len(self.handled) > 100:
            self.handled.pop(next(iter(self.handled)))
        for ref in removed:
            self.queue(ref, before[ref][0], _payload(ref[2], "clear_notification"))
        for ref in after.keys() - before.keys():
            settings, prompt = after[ref]
            _, route, key = ref
            actions = [
                {"action": f"{ACTION}{route}:{key}:{choice}", "title": title,
                 "authenticationRequired": True}
                for choice, title in list(choices(prompt).items())[:3]
            ]
            self.queue(ref, settings, _payload(key, _message(self.host.state, prompt), actions))

    def queue(self, ref, settings, payload):
        async def deliver():
            async with self.locks[settings["target"]]:
                try:
                    await self.send(ref[0], settings, payload, ref)
                except (HomeAssistantError, TimeoutError, ValueError, OSError):
                    _LOGGER.warning("Phone delivery failed; use the HA Party panel")

        self.hass.async_create_task(deliver())

    async def respond(self, event):
        action = event.data.get("action")
        if not isinstance(action, str) or not action.startswith(ACTION):
            return
        parts = action.removeprefix(ACTION).split(":")
        if len(parts) != 3 or self.host.closed:
            return
        route, key, choice = parts
        active = _outbox(self.host.state)
        uid = event.context.user_id
        if not uid or event.origin != EventOrigin.remote:
            # Never infer a responder from the route. Offer only the signed-in page.
            for ref, (settings, _) in active.items():
                if ref[1:] == (route, key) and ref not in self.unverified:
                    self.unverified.add(ref)
                    self.queue(ref, settings, _payload(key, "Open HA Party to confirm your choice."))
            return
        ref = (uid, route, key)
        if ref not in active:
            if (old := self.handled.pop(ref, None)) and self.host.state["hosts"].get(uid) == old:
                self.queue(ref, old, _payload(key, "Already handled or expired."))
            return
        settings, prompt = active[ref]
        user = await self.hass.auth.async_get_user(uid)
        if not eligible(user) or choice not in list(choices(prompt))[:3]:
            return
        try:
            await self.host.apply({
                "op": "answer", "session": prompt["session"], "activity": prompt["activity"],
                "prompt": key, "choice": choice,
            }, user=user, phone=settings)
        except (Conflict, PermissionError):
            return
        except OSError:
            _LOGGER.warning("Could not verify phone response; check the panel")
