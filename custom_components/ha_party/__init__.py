"""Local, administrator-controlled party hosting for Home Assistant."""

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

import probatio
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PANEL, TITLE
from .director import Conflict, empty_state, next_wake, transition

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)
SIGNAL = f"{DOMAIN}_updated"
MODULE = "/ha_party/panel.js"


def _store(hass: HomeAssistant, entry: ConfigEntry) -> Store:
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True, atomic_writes=True)


class Host:
    """Own one workspace, one lock and at most one scheduled wakeup."""

    def __init__(self, hass: HomeAssistant, store: Store, state: dict) -> None:
        self.hass = hass
        self.store = store
        self.state = state
        self.lock = asyncio.Lock()
        self.cancel = None
        self.closed = False

    @callback
    def snapshot(self) -> dict:
        return {**self.state, "now": int(dt_util.now().timestamp())}

    @callback
    def schedule(self, retry: bool = False) -> None:
        if self.cancel:
            self.cancel()
            self.cancel = None
        stamp = next_wake(self.state)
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

    async def apply(self, command: dict | None) -> None:
        async with self.lock:
            if self.closed:
                raise Conflict("HA Party is offline.")
            candidate, events = transition(self.state, command, dt_util.now())
            if candidate != self.state:
                await self.store.async_save(candidate)
                # Core can log some I/O errors without raising them.
                if await self.store.async_load() != candidate:
                    raise OSError("Could not verify party state")
                self.state = candidate
                async_dispatcher_send(self.hass, SIGNAL)
                for event in events:
                    self.hass.bus.async_fire(f"{DOMAIN}_event", event)
            self.schedule()

    async def close(self) -> None:
        async with self.lock:
            self.closed = True
            if self.cancel:
                self.cancel()
                self.cancel = None


@websocket_api.websocket_command({"type": f"{DOMAIN}/subscribe"})
@websocket_api.require_admin
@callback
def subscribe(hass, connection, msg):
    """Push snapshots on changes, including initial load and reconnect."""
    request_id = msg["id"]

    @callback
    def send():
        host = hass.data.get(DOMAIN)
        if connection.user.is_admin:
            connection.send_event(request_id, host.snapshot() if host else None)

    connection.subscriptions[request_id] = async_dispatcher_connect(hass, SIGNAL, send)
    connection.send_result(request_id)
    send()


@websocket_api.websocket_command({
    "type": f"{DOMAIN}/command",
    probatio.Required("command"): dict,
})
@websocket_api.require_admin
@websocket_api.async_response
async def handle_command(hass, connection, msg):
    """Apply one revision-checked command from the host panel."""
    if not (host := hass.data.get(DOMAIN)):
        connection.send_error(msg["id"], "unavailable", "HA Party is offline.")
        return
    try:
        await host.apply(msg["command"])
    except Conflict as err:
        connection.send_error(msg["id"], "conflict", str(err))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_input", str(err))
    except OSError:
        connection.send_error(msg["id"], "save_failed", "Unable to verify the save.")
    else:
        connection.send_result(msg["id"], host.snapshot())


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register static panel code and authenticated APIs once per Core process."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(MODULE, str(Path(__file__).with_name("panel.js")), False)
    ])
    for handler in (subscribe, handle_command):
        websocket_api.async_register_command(hass, handler)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if DOMAIN in hass.data or frontend.async_panel_exists(hass, PANEL):
        _LOGGER.error("HA Party is already loaded or the sidebar path is in use")
        return False
    store = _store(hass, entry)
    state = await store.async_load()
    host = Host(hass, store, empty_state() if state is None else state)
    await panel_custom.async_register_panel(
        hass, frontend_url_path=PANEL, webcomponent_name="ha-party-panel",
        sidebar_title=TITLE, sidebar_icon="mdi:party-popper",
        module_url=MODULE, require_admin=True,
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
    await _store(hass, entry).async_remove()
