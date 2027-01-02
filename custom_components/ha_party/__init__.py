"""Local, administrator-controlled party hosting for Home Assistant."""

import asyncio
import logging
from copy import deepcopy
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path

import probatio
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import audio, games, library, music, programmes, radio, rooms, studio
from .const import DOMAIN, PANEL, TITLE
from .director import (
    GUEST_OPS,
    Conflict,
    choices,
    empty_state,
    next_wake,
    pace_hint,
    transition,
)
from .notifications import Phones, configure, destinations, directory, eligible

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)
SIGNAL = f"{DOMAIN}_updated"
MODULE = "/ha_party/panel.js"


def _store(hass: HomeAssistant, entry: ConfigEntry) -> Store:
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True, atomic_writes=True)


class Host:
    """Own one workspace, one lock and at most one scheduled wakeup."""

    def __init__(self, hass: HomeAssistant, store: Store, state: dict, entry_id: str) -> None:
        self.hass = hass
        self.store = store
        self.state = state
        self.lock = asyncio.Lock()
        self.excerpt_lock = asyncio.Lock()
        self.recordings = studio.Recordings(hass, entry_id)
        self.oneoff = None
        self.cancel = None
        self.closed = False
        self.music = music.Music(self, lambda: async_dispatcher_send(hass, SIGNAL))
        self.rooms = rooms.Rooms(self, lambda: async_dispatcher_send(hass, SIGNAL))
        self.recovering = bool(state["live"])
        self.phones = Phones(self)
        self.stop_phone = hass.bus.async_listen("mobile_app_notification_action", self.phones.respond)
        self.stop_presence = None
        self.watching = None

    def allowed(self, user):
        return user.is_active and (user.is_admin or user.id in self.state.get("hosts", {}))

    @callback
    def snapshot(self, user) -> dict | None:
        """Project on every send, including command replies and revocation."""
        if not self.allowed(user):
            return None
        stamp = int(dt_util.now().timestamp())
        live = self.state["live"]
        result = {"revision": self.state["revision"], "now": stamp,
                  "plans": {}, "live": None, "admin": user.is_admin}
        if user.is_admin:
            result["plans"] = self.state["plans"]
            result["rooms"] = self.state.get("rooms", {"devices": {}, "looks": {}})
            result["effects"] = self.rooms.view()
            result["packs"] = library.catalogue(self.state)
            result["hosts"] = {
                uid: {"mode": host["mode"], "target": host["target"]}
                for uid, host in self.state.get("hosts", {}).items()
            }
        if not live or "guests" not in live:
            return result
        current = live["current"]
        view = result["live"] = {
            "session": live["session"], "name": self.state["plans"][live["plan"]]["name"],
            "current": {k: current[k] for k in ("id", "name", "due", "over", "warned")}
            if current else None,
            "guests": {key: {k: guest[k] for k in ("name", "group", "status")}
                       for key, guest in live["guests"].items()},
            "prompts": [{**p, "choices": choices(p)} for p in live["prompts"].values()],
            "queued": live["queued"], "undo_guest": bool(live.get("undo_guest")),
            "hint": pace_hint(self.state, stamp),
            "game": games.view(self.state), "results": list(live.get("results", {}).values()),
            "cues": [{k: m[k] for k in ("id", "name", "time", "at", "status", "trigger",
                                         "until", "showing", "routing", "auto", "audio", "display") if k in m}
                     for m in live["moments"] if "trigger" in m],
        }
        if user.is_admin:
            view.update({k: live[k] for k in ("plan", "activities", "status", "pace", "moments")})
            view["undo"] = bool(live.get("undo"))
            view["radio"] = radio.view(self.state, stamp)
            view["music"] = self.music.view()
        return result

    @callback
    def watch_presence(self):
        live = self.state["live"]
        session = live and live["session"]
        if self.watching == session:
            return
        self.watching = session
        if self.stop_presence:
            self.stop_presence()
            self.stop_presence = None
        if not live:
            return
        sources = {g["source"] for g in live["guests"].values() if g["source"]}
        sheet = radio.studio_for(self.state)
        player = sheet and radio.source(self.state)
        if player:
            sources.add(player)

        @callback
        def changed(event):
            old, new = event.data["old_state"], event.data["new_state"]
            if event.data["entity_id"] == player:
                if not self.music.active and radio.boundary(old, new):
                    self.hass.async_create_task(self.track_changed(session))
                return
            if (old and new and old.state not in ("on", "home", "unknown", "unavailable")
                    and new.state in ("on", "home")):
                self.hass.async_create_task(self.suggest(session, new.entity_id))

        if sources:
            self.stop_presence = async_track_state_change_event(self.hass, list(sources), changed)

    async def track_changed(self, session):
        try:
            await self.apply({"op": "dj_boundary", "session": session})
        except Conflict:
            pass

    async def suggest(self, session, source):
        try:
            await self.apply({"op": "suggest", "session": session, "source": source})
        except Conflict:
            pass  # The party ended before this hint acquired the lock.

    @callback
    def schedule(self, retry: bool = False) -> None:
        if self.cancel:
            self.cancel()
            self.cancel = None
        stamp = next_wake(self.state)
        times = radio.deadlines(self.state)
        if times:
            stamp = min(times + ([stamp] if stamp is not None else []))
        if stamp is not None and not self.closed:
            if retry:
                stamp = int(dt_util.now().timestamp()) + 15
            self.cancel = async_track_point_in_utc_time(
                self.hass, self.wake, datetime.fromtimestamp(stamp, UTC)
            )

    async def wake(self, _event=None) -> None:
        """Resolve overdue timers after startup and whenever the next one fires."""
        try:
            await self.apply(None)
        except Exception:
            _LOGGER.exception("Unable to process a party timer")
            self.schedule(retry=True)

    async def commit(self, candidate, events):
        """Publish only a verified save, then retire unreferenced audio."""
        await self.store.async_save(candidate)
        if await self.store.async_load() != candidate:
            raise OSError("Could not verify party state")
        previous, self.state = self.state, candidate
        self.rooms.sync(previous["live"])
        self.music.sync(previous["live"])
        async_dispatcher_send(self.hass, SIGNAL)
        for event in events:
            self.hass.bus.async_fire(f"{DOMAIN}_event", event)
        self.phones.changed(previous)
        if previous.get("studios") != candidate.get("studios"):
            await self.recordings.remove(studio.assets(previous) - studio.assets(candidate))
        if previous.get("banks") != candidate.get("banks"):
            await self.recordings.remove(library.assets(previous) - library.assets(candidate))

    async def apply(self, command: dict | None, *, user=None, phone=None):
        if command and command.get("op") == "test_host":
            if self.closed or not user or not user.is_admin or not user.is_active:
                raise PermissionError
            await self.phones.test(command.get("user"))
            return
        async with self.lock:
            if self.closed:
                raise Conflict("HA Party is offline.")
            op = command.get("op") if command else None
            clip = None
            if user is not None:
                if (not self.allowed(user) or op in ("suggest", "dj_boundary")
                        or (op in ("dj_claim", "dj_done") and radio.output(self.state))
                        or (not user.is_admin and op not in (*GUEST_OPS, "answer", "cue"))):
                    raise PermissionError
                if phone is not None and (
                    self.state["hosts"].get(user.id) != phone or not eligible(user)
                    or (user.id, phone["target"]) not in destinations(self.hass)
                ):
                    raise PermissionError
            now = dt_util.now()
            stamp = int(now.timestamp())
            if self.recovering:
                recovered = deepcopy(self.state)
                programmes.recover(recovered["live"], stamp)
                if recovered != self.state:
                    recovered["revision"] += 1
                    await self.commit(recovered, [])
                self.recovering = False
            if op == "start" and (self.rooms.test or self.rooms.jobs or self.rooms.owned):
                raise Conflict("Wait for the room test or finish restoring devices.")
            if op in radio.LIVE_OPS:
                candidate, events = transition(self.state, None, now)
                radio.update(self.state, candidate, events, stamp)
                radio.command(candidate, command, stamp)
                if op == "dj_say":
                    key = command.get("preview")
                    preview = self.recordings.previews.get(key) if isinstance(key, str) else None
                    if not preview or preview[:2] != (user.id, command["session"]):
                        raise Conflict("Preview this message again.")
                    self.oneoff = preview[2]
                    del self.recordings.previews[key]
                if op == "dj_claim":
                    item = candidate["live"]["radio"]["speaking"]
                    try:
                        clip = (self.oneoff if item["cue"] == "oneoff"
                                else await self.recordings.read(item["take"]))
                    except (ValueError, OSError):
                        clip = None
                    if not clip:
                        radio.command(candidate, {**command, "op": "dj_done", "failed": True}, stamp)
            elif op == "set_host":
                if command.get("revision") != self.state["revision"]:
                    raise Conflict("Hosts changed. Review the latest list.")
                candidate, events = deepcopy(self.state), []
                await configure(self.hass, candidate, command)
                candidate["revision"] += 1
            else:
                if op == "suggest":
                    if not self.state["live"]:
                        return
                    command = {**command, "revision": self.state["revision"]}
                if op in ("save", "delete", "start") and self.recordings.lock.locked():
                    raise Conflict("Wait for the current recording to finish.")
                candidate, events = transition(self.state, command, now)
                if op in ("save", "delete", "save_as"):
                    studio.sync_plans(self.state, candidate, command)
            if op not in radio.LIVE_OPS:
                radio.update(self.state, candidate, events, stamp)
            if radio.studio_for(candidate):
                source = radio.source(candidate)
                queue = candidate["live"]["radio"]["queue"]
                if source and queue and (self.hass.states.is_state(source, "idle")
                        or (radio.output(candidate) and self.hass.states.is_state(source, "paused"))):
                    queue[0]["direct"] = True
            if candidate != self.state:
                candidate["revision"] = self.state["revision"] + 1
                await self.commit(candidate, events)
                if not candidate["live"]:
                    self.recordings.previews.clear()
                if not any(i["cue"] == "oneoff" for i in
                           (candidate["live"] or {}).get("radio", {}).get("queue", [])):
                    self.oneoff = None
            else:
                self.music.sync(candidate["live"])
            self.watch_presence()
            self.schedule()
            return clip

    async def close(self) -> None:
        async with self.lock:
            if self.rooms.test:
                self.rooms.finish_test()
                await asyncio.gather(*self.rooms.jobs.values(), return_exceptions=True)
            self.closed = True
            self.stop_phone()
            if self.stop_presence:
                self.stop_presence()
            if self.cancel:
                self.cancel()
                self.cancel = None
        await self.music.close()
        await self.rooms.close()


def require_host(handler):
    @wraps(handler)
    @callback
    def check(hass, connection, msg):
        host = hass.data.get(DOMAIN)
        if not connection.user.is_admin and (not host or not host.allowed(connection.user)):
            raise Unauthorized
        return handler(hass, connection, msg)
    return check


@websocket_api.websocket_command({"type": f"{DOMAIN}/directory"})
@websocket_api.require_admin
@websocket_api.async_response
async def host_directory(hass, connection, msg):
    connection.send_result(msg["id"], await directory(hass))


@websocket_api.websocket_command({"type": f"{DOMAIN}/subscribe"})
@require_host
@callback
def subscribe(hass, connection, msg):
    """Push snapshots on changes, including initial load and reconnect."""
    request_id = msg["id"]

    @callback
    def send():
        host = hass.data.get(DOMAIN)
        connection.send_event(request_id, host.snapshot(connection.user) if host else None)

    connection.subscriptions[request_id] = async_dispatcher_connect(hass, SIGNAL, send)
    connection.send_result(request_id)
    send()


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/command",
    probatio.Required("command"): dict,
})
@require_host
@websocket_api.async_response
async def handle_command(hass, connection, msg):
    """Apply one revision-checked command from the host panel."""
    if not (host := hass.data.get(DOMAIN)):
        connection.send_error(msg["id"], "unavailable", "HA Party is offline.")
        return
    try:
        clip = await host.apply(msg["command"], user=connection.user)
    except PermissionError:
        connection.send_error(msg["id"], "unauthorized", "Host access required.")
    except Conflict as err:
        connection.send_error(msg["id"], "conflict", str(err))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_input", str(err))
    except OSError:
        connection.send_error(msg["id"], "save_failed", "Unable to verify the save.")
    else:
        result = host.snapshot(connection.user)
        if clip and result and result["admin"]:
            result["clip"] = clip
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/studio",
    probatio.Required("command"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def handle_studio(hass, connection, msg):
    if not (host := hass.data.get(DOMAIN)):
        connection.send_error(msg["id"], "unavailable", "HA Party is offline.")
        return
    try:
        result = await studio.handle(host, connection.user, msg["command"])
    except PermissionError:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
    except Conflict as err:
        connection.send_error(msg["id"], "conflict", str(err))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_input", str(err))
    except OSError:
        connection.send_error(msg["id"], "save_failed", "Unable to verify the recording or save.")
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/music",
    probatio.Required("command"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def handle_music(hass, connection, msg):
    host = hass.data.get(DOMAIN)
    if not host or host.closed or not connection.user.is_active:
        connection.send_error(msg["id"], "unavailable", "HA Party is offline.")
        return
    try:
        result = await host.music.control(msg["command"])
    except ValueError as err:
        connection.send_error(msg["id"], "music", str(err))
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/library",
    probatio.Required("command"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def handle_library(hass, connection, msg):
    host = hass.data.get(DOMAIN)
    if not host:
        connection.send_error(msg["id"], "unavailable", "HA Party is offline.")
        return
    cmd = msg["command"]
    handler = library.excerpt if cmd.get("op") == "excerpt" else library.manage
    try:
        result = await handler(host, connection.user, cmd)
    except PermissionError:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_input", str(err))
    except OSError:
        connection.send_error(msg["id"], "save_failed", "Unable to verify the pack or recording.")
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/check_time",
    probatio.Required("command"): dict,
})
@require_host
@callback
def check_time(hass, connection, msg):
    host = hass.data.get(DOMAIN)
    if not host or host.closed or not host.state["live"]:
        connection.send_error(msg["id"], "unavailable", "No live party.")
        return
    try:
        result = rooms.reschedule_preview(host.state, msg["command"], dt_util.now())
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_input", str(err))
    else:
        connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/rooms",
    probatio.Required("command"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def handle_rooms(hass, connection, msg):
    host = hass.data.get(DOMAIN)
    if not host or host.closed or not connection.user.is_active:
        connection.send_error(msg["id"], "unavailable", "HA Party is offline.")
        return
    cmd = msg["command"]
    try:
        async with host.lock:
            if host.closed:
                raise Conflict("HA Party is offline.")
            if cmd.get("op") == "save":
                await rooms.save(host, cmd)
                result = host.snapshot(connection.user)
            else:
                result = host.rooms.control(cmd)
    except ValueError as err:
        connection.send_error(msg["id"], "rooms", str(err))
    except OSError:
        connection.send_error(msg["id"], "save_failed", "Could not verify room settings.")
    else:
        connection.send_result(msg["id"], result)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register static panel code and authenticated APIs once per Core process."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(MODULE, str(Path(__file__).with_name("panel.js")), False)
    ])
    hass.http.register_view(audio.AudioView())
    hass.http.register_view(rooms.ScreenView())
    for handler in (subscribe, handle_command, host_directory, handle_studio, handle_music,
                    handle_library, handle_rooms, check_time):
        websocket_api.async_register_command(hass, handler)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if DOMAIN in hass.data or frontend.async_panel_exists(hass, PANEL):
        _LOGGER.error("HA Party is already loaded or the sidebar path is in use")
        return False
    store = _store(hass, entry)
    state = await store.async_load()
    host = Host(hass, store, empty_state() if state is None else state, entry.entry_id)
    await panel_custom.async_register_panel(
        hass, frontend_url_path=PANEL, webcomponent_name="ha-party-panel",
        sidebar_title=TITLE, sidebar_icon="mdi:party-popper",
        module_url=MODULE, require_admin=False,
    )
    hass.data[DOMAIN] = host
    async_dispatcher_send(hass, SIGNAL)
    if hass.state is CoreState.running:
        await host.wake()
    else:
        entry.async_on_unload(
            hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, host.wake)
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await hass.data[DOMAIN].close()
    del hass.data[DOMAIN]
    frontend.async_remove_panel(hass, PANEL)
    async_dispatcher_send(hass, SIGNAL)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the workspace only when the user deletes its config entry."""
    store = _store(hass, entry)
    state = await store.async_load()
    await studio.Recordings(hass, entry.entry_id).remove(studio.assets(state or {}) | library.assets(state or {}))
    await store.async_remove()
