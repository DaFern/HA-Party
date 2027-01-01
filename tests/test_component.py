"""Exercise HA's panel, event bus, command schemas and lifecycle in isolation."""

import asyncio
import importlib.util
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

if importlib.util.find_spec("homeassistant"):
    from homeassistant.components import frontend
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState, HomeAssistant, callback
    from homeassistant.exceptions import Unauthorized

    from custom_components import ha_party as party
    from custom_components.ha_party.config_flow import PartyConfigFlow


class MemoryStore:
    state = None

    async def async_load(self):
        return deepcopy(self.state)

    async def async_save(self, state):
        self.state = deepcopy(state)

    async def async_remove(self):
        self.state = None


@unittest.skipUnless(importlib.util.find_spec("homeassistant"), "Requires Home Assistant")
class ComponentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.hass = HomeAssistant(directory)
        self.addCleanup(self.hass.import_executor.shutdown)
        self.hass.http = AsyncMock()
        self.store = MemoryStore()
        self.enterContext(patch.object(party, "_store", return_value=self.store))
        self.entry = Mock(entry_id="example")
        self.assertTrue(await party.async_setup(self.hass, {}))
        self.hass.http.async_register_static_paths.assert_awaited_once()
        self.hass.state = CoreState.running
        self.assertTrue(await party.async_setup_entry(self.hass, self.entry))
        self.events = []

        @callback
        def record(event):
            self.events.append(event.data)

        self.hass.bus.async_listen("ha_party_event", record)
        self.host = self.hass.data["ha_party"]

    async def asyncTearDown(self):
        if "ha_party" in self.hass.data:
            await party.async_unload_entry(self.hass, self.entry)
        await self.hass.async_block_till_done()

    async def create(self):
        await self.host.apply({
            "op": "save", "revision": 0, "name": "Test party", "moments": [],
            "activities": [{"name": "Games", "minutes": 15, "short": 5, "priority": "must"}],
        })
        return next(iter(self.host.state["plans"]))

    async def test_reload_startup_and_removal(self):
        self.assertEqual(PartyConfigFlow.VERSION, 1)
        self.assertTrue(frontend.async_panel_exists(self.hass, "ha-party"))
        key = await self.create()
        await self.host.apply({"op": "start", "id": key, "revision": 1})
        game = self.host.state["live"]["activities"][0]["id"]
        await self.host.apply({"op": "play", "activity_id": game, "revision": 2})
        await self.host.apply({
            "op": "edit_tonight", "revision": 3, "session": self.host.state["live"]["session"],
            "activities": [
                {"name": "Food", "minutes": 10, "short": 5, "priority": "optional"},
                *self.host.state["live"]["activities"],
            ],
        })
        self.assertIsNotNone(self.host.cancel)
        await party.async_unload_entry(self.hass, self.entry)
        self.assertIsNone(self.host.cancel)
        self.assertFalse(frontend.async_panel_exists(self.hass, "ha-party"))
        self.store.state["live"]["current"]["due"] = 1
        self.hass.state = CoreState.starting
        await party.async_setup_entry(self.hass, self.entry)
        self.assertFalse(self.store.state["live"]["current"]["over"])
        self.hass.state = CoreState.running
        self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await self.hass.async_block_till_done()
        self.assertTrue(self.store.state["live"]["current"]["over"])
        self.assertEqual(self.store.state["live"]["current"]["id"], game)
        self.assertEqual(self.store.state["live"]["activities"][1]["id"], game)
        self.assertEqual([e["kind"] for e in self.events],
                         ["party_started", "activity_started", "time_up"])
        self.assertEqual(len({e["session"] for e in self.events}), 1)
        await party.async_unload_entry(self.hass, self.entry)
        await party.async_remove_entry(self.hass, self.entry)
        self.assertIsNone(self.store.state)

    async def test_websocket_permissions_and_updates(self):
        connection = Mock(subscriptions={})
        connection.user.is_admin = False
        handlers = self.hass.data["websocket_api"]
        subscribe, _ = handlers["ha_party/subscribe"]
        handle, schema = handlers["ha_party/command"]
        msg = schema({
            "id": 2, "type": "ha_party/command",
            "command": {
                "op": "save", "revision": 0, "name": "Test party",
                "moments": [], "activities": [],
            },
        })
        with self.assertRaises(Unauthorized):
            subscribe(self.hass, connection, {"id": 1})
        with self.assertRaises(Unauthorized):
            handle(self.hass, connection, msg)
        connection.user.is_admin = True
        subscribe(self.hass, connection, {"id": 1})
        self.assertEqual(connection.send_event.call_args.args[1]["revision"], 0)
        handle(self.hass, connection, msg)
        await self.hass.async_block_till_done()
        self.assertEqual(connection.send_event.call_args.args[1]["revision"], 1)
        handle(self.hass, connection, msg)
        await self.hass.async_block_till_done()
        self.assertEqual(connection.send_error.call_args.args[1], "conflict")
        connection.subscriptions.pop(1)()

    async def test_failed_save_does_not_publish(self):
        key = await self.create()
        self.store.async_save = AsyncMock()
        with self.assertRaises(OSError):
            await self.host.apply({"op": "start", "revision": 1, "id": key})
        self.assertIsNone(self.host.state["live"])
        self.assertEqual(self.events, [])

    async def test_two_hosts_start_once(self):
        key = await self.create()
        command = {"op": "start", "revision": 1, "id": key}
        results = await asyncio.gather(
            self.host.apply(command), self.host.apply(command), return_exceptions=True
        )
        self.assertEqual(results.count(None), 1)
        self.assertEqual(sum(isinstance(r, party.Conflict) for r in results), 1)
        self.assertEqual([e["kind"] for e in self.events], ["party_started"])
