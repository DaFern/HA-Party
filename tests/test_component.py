"""Exercise HA's panel, event bus, command schemas and lifecycle in isolation."""

import asyncio
import importlib.util
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

if importlib.util.find_spec("homeassistant"):
    from homeassistant.components import frontend
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import (
        Context,
        CoreState,
        EventOrigin,
        HomeAssistant,
        callback,
    )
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

    async def prepare_hosts(self):
        self.users = {uid: SimpleNamespace(id=uid, name=uid, is_active=True, is_admin=uid == "one",
                                           system_generated=False) for uid in ("one", "two", "other")}
        self.hass.auth = AsyncMock()
        self.hass.auth.async_get_user.side_effect = self.users.get
        self.hass.auth.async_get_users.return_value = list(self.users.values())
        self.hass.config_entries = Mock()
        self.hass.config_entries.async_loaded_entries.return_value = [
            SimpleNamespace(entry_id=uid, data={"user_id": uid, "device_name": uid})
            for uid in self.users
        ]
        self.sent = []

        @callback
        def deliver(call):
            self.sent.append((call.service, call.data))

        for uid in self.users:
            self.hass.services.async_register("notify", f"mobile_app_{uid}", deliver)
        self.now = datetime.now(UTC).replace(microsecond=0)
        self.enterContext(patch.object(party.dt_util, "now", side_effect=lambda: self.now))
        await self.host.apply({"op": "save", "revision": 0, "name": "Test", "moments": [],
                               "activities": [{"name": "Game", "minutes": 15, "short": 5,
                                               "priority": "must"}],
                               "guests": [{"name": "Friend", "note": "private",
                                           "source": "person.guest", "line": "unpublished"}]})
        key = next(iter(self.host.state["plans"]))
        for uid, mode in [("one", "all"), ("two", "important")]:
            await self.command("set_host", user=uid, target=uid, mode=mode)
        await self.command("start", id=key)
        live = self.host.state["live"]
        self.session = live["session"]
        self.guest = next(iter(live["guests"]))
        self.game = live["activities"][0]["id"]

    async def command(self, op, **params):
        await self.host.apply({"op": op, "revision": self.host.state["revision"], **params},
                              user=self.users["one"])

    async def advance(self, seconds):
        self.now += timedelta(seconds=seconds)
        await self.host.apply(None)
        await self.hass.async_block_till_done()

    def reply(self, action, uid):
        self.hass.bus.async_fire("mobile_app_notification_action",
                                 {"action": action, "user_id": "two"}, EventOrigin.remote,
                                 context=Context(user_id=uid))

    async def test_scoped_subscription_and_revocation(self):
        await self.prepare_hosts()
        handlers = self.hass.data["websocket_api"]
        subscribe, _ = handlers["ha_party/subscribe"]
        handle, _ = handlers["ha_party/command"]
        directory, _ = handlers["ha_party/directory"]
        conn = Mock(user=self.users["two"], subscriptions={})
        subscribe(self.hass, conn, {"id": 1})
        with self.assertRaises(Unauthorized):
            directory(self.hass, conn, {"id": 2})
        for op in ("end", "set_host", "save_as", "suggest", "test_host", "play"):
            handle(self.hass, conn, {"id": 3, "command": {"op": op}})
            await self.hass.async_block_till_done()
            self.assertEqual(conn.send_error.call_args.args[1], "unauthorized")
        self.host.state["live"]["answers"] = ["unreleased"]
        handle(self.hass, conn, {"id": 4, "command": {
            "op": "check_in", "session": self.session, "ids": [self.guest],
            "revision": self.host.state["revision"],
        }})
        await self.hass.async_block_till_done()
        for result in (conn.send_result.call_args.args[1], conn.send_event.call_args.args[1]):
            self.assertFalse(result["plans"])
            self.assertNotIn("hosts", result)
            for secret in ("private", "unpublished", "person.guest", "unreleased"):
                self.assertNotIn(secret, str(result))
        await self.command("set_host", user="two", mode="remove")
        self.assertIsNone(conn.send_event.call_args.args[1])
        with self.assertRaises(Unauthorized):
            handle(self.hass, conn, {"id": 5, "command": {"op": "undo_guest"}})
        conn.subscriptions.pop(1)()

    async def test_presence_recovery_and_identity_fallback(self):
        await self.prepare_hosts()
        self.hass.states.async_set("person.guest", "not_home")
        self.hass.states.async_set("person.guest", "home")
        await self.hass.async_block_till_done()
        self.assertFalse(self.sent)
        await self.advance(11)
        self.assertEqual(len(self.sent), 2)
        self.assertNotIn("private", str(self.sent))
        self.assertNotIn("Friend", str(self.sent))
        payload = dict(self.sent)["mobile_app_two"]["data"]
        action = payload["actions"][0]["action"]
        self.assertIn("/ha-party?decision=", payload["url"])
        await party.async_unload_entry(self.hass, self.entry)
        await party.async_setup_entry(self.hass, self.entry)
        self.host = self.hass.data["ha_party"]
        await self.hass.async_block_till_done()
        self.assertEqual(len(self.sent), 2)
        self.reply(action, "other")
        self.reply(action, "one")
        self.reply(action, None)
        await self.hass.async_block_till_done()
        self.assertEqual(len(self.sent), 3)
        self.assertEqual(self.sent[-1][1]["data"]["actions"], [])
        self.assertEqual(self.host.state["live"]["guests"][self.guest]["status"], "expected")
        self.reply(action, "two")
        await self.hass.async_block_till_done()
        self.assertEqual([e["kind"] for e in self.events], ["party_started", "welcome"])
        self.assertEqual(self.events[-1]["guests"], [])
        self.assertEqual(self.events[-1]["generic"], 1)
        self.assertEqual(sum(p["message"] == "clear_notification" for _, p in self.sent), 2)
        self.reply(action, "two")
        await self.hass.async_block_till_done()
        self.assertIn("Already handled", self.sent[-1][1]["message"])
        self.assertEqual(len(self.events), 2)

    async def test_shared_timer_phone_panel_race(self):
        await self.prepare_hosts()
        await self.command("play", activity_id=self.game)
        await self.advance(600)
        self.assertEqual([service for service, _ in self.sent], ["mobile_app_one"])
        stale = self.sent[0][1]["data"]["actions"][0]["action"]
        await self.advance(300)
        self.assertEqual(len(self.sent), 4)
        self.reply(stale, "one")
        await self.hass.async_block_till_done()
        prompt, = self.host.state["live"]["prompts"].values()
        payload = dict(self.sent)["mobile_app_two"]["data"]
        action = payload["actions"][1]["action"]
        answer = {"op": "answer", "session": self.session, "activity": self.game,
                  "prompt": prompt["id"], "choice": "finish"}
        before = self.host.state["revision"]
        async with self.host.lock:
            self.reply(action, "two")
            await asyncio.sleep(0)
            panel = asyncio.create_task(self.host.apply(answer, user=self.users["one"]))
        await asyncio.gather(panel, return_exceptions=True)
        await self.hass.async_block_till_done()
        self.assertEqual(self.host.state["revision"], before + 1)
        self.assertFalse(self.host.state["live"]["prompts"])
        current = self.host.state["live"]["current"]
        if current:
            self.assertEqual(current["due"], int(self.now.timestamp()) + 600)
            self.assertNotIn("activity_done", [e["kind"] for e in self.events])
        else:
            self.assertEqual(self.events[-1]["kind"], "activity_done")
        with self.assertRaises(party.Conflict):
            await self.host.apply(answer, user=self.users["two"])

    async def test_target_ownership_panel_only_and_end(self):
        await self.prepare_hosts()
        with self.assertRaises(ValueError):
            await self.command("set_host", user="two", mode="all", target="one")
        await self.command("test_host", user="two")
        self.assertEqual(self.sent.pop()[0], "mobile_app_two")
        await self.command("set_host", user="two", mode="panel")
        await self.command("walk_in", session=self.session, name="Visitor")
        await self.advance(11)
        self.assertEqual(len(self.sent), 1)
        action = self.sent[0][1]["data"]["actions"][0]["action"]
        await self.command("end")
        self.reply(action, "one")
        await self.hass.async_block_till_done()
        self.assertIsNone(self.host.state["live"])
        self.assertEqual([e["kind"] for e in self.events], ["party_started", "party_ended"])
