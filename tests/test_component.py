"""Exercise HA's panel, event bus, command schemas and lifecycle in isolation."""

import asyncio
import importlib.util
import json
import unittest
from base64 import b64encode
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
        self.hass.http.register_view = Mock()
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

    async def test_pack_and_reveal_over_real_websocket_handlers(self):
        await self.prepare_hosts()
        await self.command("end")
        handlers = self.hass.data["websocket_api"]
        connections = [Mock(user=self.users[uid], subscriptions={}) for uid in ("one", "two")]
        admin, guest = connections
        for conn in connections:
            handlers["ha_party/subscribe"][0](self.hass, conn, {"id": 1})
        with self.assertRaises(Unauthorized):
            handlers["ha_party/library"][0](self.hass, guest, {"id": 2, "command": {"op": "check"}})

        async def request(endpoint, op, **params):
            name = "ha_party/" + endpoint
            handle, schema = handlers[name]
            admin.send_result.reset_mock()
            handle(self.hass, admin, schema({"id": 2, "type": name, "command": {
                "op": op, "revision": self.host.state["revision"], **params,
            }}))
            await self.hass.async_block_till_done()
            admin.send_result.assert_called_once()
            return admin.send_result.call_args.args[1]

        source = json.dumps({"name": "Private", "kind": "quiz", "items": [
            {"question": "First prompt", "answer": "Hidden1"},
            {"question": "Future prompt", "answer": "Hidden2"},
        ]})
        result = await request("library", "import", source=source)
        bank = result["bank"]
        self.assertEqual(await request("library", "check", bank=bank), {"count": 2, "missing": []})
        plan_id, plan = next(iter(self.host.state["plans"].items()))
        row = dict(plan["activities"][0], question=True,
                   game={"kind": "quiz", "bank": bank, "questions": 2})
        await self.command("save", id=plan_id, name=plan["name"], moments=[], activities=[row])
        with self.assertRaisesRegex(ValueError, "Detach"):
            await party.library.manage(self.host, admin.user, {"op": "remove", "bank": bank,
                                      "revision": self.host.state["revision"]})
        await self.command("start", id=plan_id)
        await self.command("play", activity_id=row["id"])
        context = {"activity": row["id"], "session": self.host.state["live"]["session"]}
        response = await request("command", "game", action="next", **context)
        self.assertEqual(response["live"]["game"]["prompt"], "First prompt")
        self.assertEqual(await self.screen(), {"text": "First prompt"})
        old_key = self.host.rooms.key
        for conn in connections:
            payloads = str(conn.send_event.call_args_list) + str(conn.send_result.call_args_list)
            self.assertNotIn("Hidden", payloads)
            self.assertNotIn("Future prompt", payloads)
        self.assertNotIn("packs", self.host.snapshot(guest.user))
        with self.assertRaises(PermissionError):
            await self.host.apply({"op": "game", "action": "reveal", **context}, user=guest.user)
        await party.async_unload_entry(self.hass, self.entry)
        await party.async_setup_entry(self.hass, self.entry)
        self.host = self.hass.data["ha_party"]
        self.assertEqual(self.host.snapshot(guest.user)["live"]["game"], response["live"]["game"])
        await request("command", "game", action="reveal", **context)
        self.assertEqual(await self.screen(), {"text": "First prompt"})
        with self.assertRaises(party.rooms.web.HTTPNotFound):
            await self.screen(old_key)
        await self.advance(901)
        for conn in connections:
            payload = conn.send_event.call_args.args[1]
            self.assertEqual(payload["live"]["game"]["answer"], "Hidden1")
            self.assertNotIn("Hidden2", str(payload))
            conn.subscriptions[1]()
        self.assertNotIn("Hidden", str(self.events) + str(self.sent))
        self.assertTrue(self.sent)

    def room(self, op, **fields):
        return self.host.rooms.control({"op": op, "revision": self.host.state["revision"], **fields})

    async def screen(self, key=None):
        request = SimpleNamespace(app={party.rooms.KEY_HASS: self.hass},
                                  headers={"X-Party-Screen": key or self.room("screen")["key"]})
        return json.loads((await party.rooms.ScreenView().post(request)).text)

    async def prepare_rooms(self):
        self.users = {"one": SimpleNamespace(id="one", is_active=True, is_admin=True)}
        self.now = datetime(2031, 12, 31, 23, 54, tzinfo=UTC)
        self.enterContext(patch.object(party.dt_util, "now", side_effect=lambda: self.now))
        self.writes = []
        self.lamp, self.tv = "light.example", "media_player.display"
        self.light_attrs = {"supported_color_modes": ["brightness"]}
        self.tv_attrs = {"source_list": ["Home", "Quiz", "Console"]}
        self.hass.states.async_set(self.lamp, "off", self.light_attrs)
        self.hass.states.async_set(self.tv, "on", dict(self.tv_attrs, source="Home"))

        @callback
        def device(call):
            entity = call.data["entity_id"]
            self.writes.append((entity, call.service, call.data.get("brightness", call.data.get("source"))))
            if entity == self.lamp:
                if call.service == "turn_on":
                    self.hass.states.async_set(entity, "on", dict(self.light_attrs, brightness=call.data["brightness"]))
                else:
                    self.hass.states.async_set(entity, "off", self.light_attrs)
            else:
                self.hass.states.async_set(entity, "on", dict(self.tv_attrs, source=call.data["source"]))

        for domain, service in (("light", "turn_on"), ("light", "turn_off"), ("media_player", "select_source")):
            self.hass.services.async_register(domain, service, device)
        self.config = {
            "devices": {self.lamp: {"limit": 20, "fixed": True}, self.tv: {"name": "Screen"}},
            "looks": {
                "Warm": {self.lamp: {"brightness": 255}, self.tv: {"source": "Quiz"}},
                "Game": {self.lamp: {"brightness": 1}, self.tv: {"source": "Console"}},
            },
        }
        handle, schema = self.hass.data["websocket_api"]["ha_party/rooms"]
        connection = Mock(user=self.users["one"])
        msg = schema({"id": 5, "type": "ha_party/rooms", "command": {
            "op": "save", "revision": 0, "rooms": self.config}})
        with self.assertRaises(Unauthorized):
            handle(self.hass, Mock(user=SimpleNamespace(is_admin=False)), msg)
        handle(self.hass, connection, msg)
        await self.hass.async_block_till_done()
        connection.send_result.assert_called_once()
        self.assertEqual(self.store.state["rooms"]["devices"][self.lamp]["limit"], 20)
        self.rows = [{"name": n, "look": n, "minutes": 10, "short": 5, "priority": "must"}
                     for n in ("Warm", "Game")]

    async def room_party(self, moments, **more):
        await self.command("save", name="Party", activities=self.rows, moments=moments, **more)
        self.plan = next(iter(self.host.state["plans"]))
        await self.command("start", id=self.plan)
        await self.hass.async_block_till_done()
        live = self.host.state["live"]
        self.session = live["session"]
        return live

    async def test_preview_midnight_and_rehearsal_restore(self):
        await self.prepare_rooms()
        self.hass.states.async_set(self.tv, "unavailable")
        draft = {"name": "Rehearse", "activities": self.rows, "moments": [
            {"name": "Midnight", "time": "00:00", "trigger": "clock", "auto": True, "display": 10},
            {"name": "Other", "time": "23:59", "trigger": "clock", "duration": 65}]}
        report = self.room("preview", draft=draft)
        self.assertIn("01 Jan 2032", report["timeline"][1])
        for word in ("Overlap", "passed", "Offline"):
            self.assertIn(word, str(report["warnings"]))
        self.hass.states.async_set(self.tv, "on", dict(self.tv_attrs, source="Home"))
        preview = self.room("test", look="Warm")
        self.assertEqual(preview["devices"], [self.lamp, self.tv])
        self.assertFalse(self.writes)
        link = self.room("test_screen")["key"]
        self.assertEqual(await self.screen(link), {})
        self.now += timedelta(minutes=5, seconds=55)
        self.room("test", look="Warm", confirm=preview["devices"])
        await self.hass.async_block_till_done()
        self.assertIn((self.lamp, "turn_on", 20), self.writes)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Quiz")
        self.now += timedelta(seconds=6)
        projected = await self.screen(link)
        self.assertEqual(projected["until"] - projected["now"], 4)
        self.room("stop_test")
        await self.hass.async_block_till_done()
        self.assertIsNone(self.host.rooms.key)
        with self.assertRaises(party.rooms.web.HTTPNotFound):
            await self.screen(link)
        self.assertFalse(self.events)
        self.assertEqual(self.host.state["revision"], 1)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Home")
        self.assertTrue(self.hass.states.is_state(self.lamp, "off"))

    async def test_input_lead_hold_and_checked_reschedule(self):
        await self.prepare_rooms()
        live = await self.room_party([{"name": "Finale", "trigger": "clock", "time": "00:00",
                                       "auto": True, "display": 10, "route": 5, "look": "Warm"}])
        args = {"session": self.session, "cue": live["moments"][0]["id"]}
        await self.advance(345)
        self.assertEqual(self.writes, [(self.tv, "select_source", "Quiz")])
        self.assertEqual(await self.screen(), {})
        await self.command("cue", action="hold", **args)
        await self.advance(5)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Home")
        self.assertEqual(await self.screen(), {})
        handle, schema = self.hass.data["websocket_api"]["ha_party/check_time"]
        conn = Mock(user=self.users["one"])
        handle(self.hass, conn, schema({"id": 6, "type": "ha_party/check_time", "command": {
            **args, "revision": self.host.state["revision"], "time": "00:01"}}))
        at = conn.send_result.call_args.args[1]["at"]
        self.assertEqual(at, self.now.timestamp() + 70)
        self.assertEqual(self.host.state["live"]["moments"][0]["status"], "held")
        await self.command("cue", action="reschedule", time="00:01", at=at, **args)
        await self.advance(55)
        await self.advance(5)
        self.assertEqual((await self.screen())["until"], at)
        await self.command("cue", action="skip", **args)
        await self.advance(10)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Home")
        self.assertFalse(any(entity == self.lamp for entity, _, _ in self.writes))
        self.assertEqual([e["kind"] for e in self.events], ["party_started"])

    async def test_room_handover_manual_override_and_stop(self):
        await self.prepare_rooms()
        live = await self.room_party([{"name": "Cake", "trigger": "tap", "message": "Cheers", "look": "Warm"}])
        first, second = live["activities"]
        await self.command("play", activity_id=first["id"])
        await self.advance(1)
        await self.command("play", activity_id=second["id"])
        await self.advance(1)
        self.assertEqual([v for e, _, v in self.writes if e == self.tv], ["Quiz", "Console"])
        args = {"session": self.session, "cue": live["moments"][0]["id"]}
        await self.command("cue", action="go", **args)
        await self.advance(1)
        self.assertEqual(await self.screen(), {"text": "Cheers"})
        self.hass.states.async_set(self.lamp, "on", dict(self.light_attrs, brightness=17))
        await self.advance(1)
        await self.command("cue", action="stop", **args)
        await self.advance(1)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Console")
        self.assertIn(self.lamp, self.host.rooms.released)
        await self.command("end")
        await self.advance(1)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Home")
        self.assertEqual(self.hass.states.get(self.lamp).attributes["brightness"], 17)
        self.assertEqual([v for e, _, v in self.writes if e == self.lamp], [20])

    async def test_scene_limits_and_independent_steps(self):
        await self.prepare_rooms()
        config = SimpleNamespace(states={self.lamp: SimpleNamespace(state="on", attributes={"brightness": 220})})
        self.hass.data[party.rooms.DATA_PLATFORM] = SimpleNamespace(
            entities={"scene.demo": SimpleNamespace(scene_config=config)})
        self.assertEqual(self.room("scene", scene="scene.demo"), {self.lamp: {"brightness": 220}})
        config.states[self.lamp].attributes["flash"] = "long"
        with self.assertRaises(ValueError):
            self.room("scene", scene="scene.demo")
        self.config["devices"][self.lamp]["fixed"] = False
        await party.rooms.save(self.host, {"revision": 1, "rooms": self.config})
        live = await self.room_party([
            {"name": "Lights", "trigger": "tap", "look": "Warm", "omit_inputs": True},
            {"name": "Screen", "trigger": "tap", "look": "Game", "omit_lights": True}])
        for moment in live["moments"]:
            await self.command("cue", session=self.session, action="go", cue=moment["id"])
            await self.advance(1)
        self.assertEqual([v for e, _, v in self.writes if e == self.tv], ["Console"])
        self.assertEqual([v for e, _, v in self.writes if e == self.lamp], [20, None])

    async def test_no_late_launch_at_restart(self):
        await self.prepare_rooms()
        await self.room_party([{"name": "Finale", "trigger": "clock", "time": "00:00",
                                "auto": True, "display": 10, "message": "Cheers", "look": "Warm"}])
        await self.advance(350)
        self.assertIn("until", await self.screen())
        await party.async_unload_entry(self.hass, self.entry)
        self.now += timedelta(seconds=11)
        await party.async_setup_entry(self.hass, self.entry)
        self.host = self.hass.data["ha_party"]
        self.assertEqual(self.host.state["live"]["moments"][0]["status"], "missed")
        self.assertEqual(await self.screen(), {})
        self.assertFalse(self.writes)
        self.assertEqual([e["kind"] for e in self.events], ["party_started"])

    async def test_slow_cleanup_yields_to_new_game(self):
        await self.prepare_rooms()
        entered, resume = asyncio.Event(), asyncio.Event()

        async def select(call):
            if call.data["source"] == "Home":
                entered.set()
                await resume.wait()
            self.hass.states.async_set(self.tv, "on", dict(self.tv_attrs, source=call.data["source"]))

        self.hass.services.async_register("media_player", "select_source", select)
        live = await self.room_party([])
        first, second = live["activities"]
        await self.command("play", activity_id=first["id"])
        await self.advance(1)
        await self.command("finish")
        await asyncio.wait_for(entered.wait(), timeout=1)
        await self.command("play", activity_id=second["id"])
        resume.set()
        await self.advance(1)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Console")
        self.assertFalse(self.host.rooms.failures)
        await self.command("end")
        await self.advance(1)
        self.assertEqual(self.hass.states.get(self.tv).attributes["source"], "Home")

    async def test_hold_rearms_only_unclaimed_audio(self):
        await self.prepare_studio()
        plan = self.host.state["plans"][self.plan]
        moment = dict(plan["moments"][0], trigger="clock", auto=True, speak=True, audio=10)
        await self.command("save", id=self.plan, **{**plan, "moments": [moment]})
        await self.publish("moment-" + moment["id"])
        await self.start_show()
        args = {"session": self.session, "cue": moment["id"]}
        at = self.host.state["live"]["moments"][0]["at"]
        await self.advance(at - int(self.now.timestamp()) - 10)
        old = self.radio["queue"][0]["id"]
        await self.command("cue", action="hold", **args)
        self.assertFalse(self.radio["queue"])
        with self.assertRaisesRegex(ValueError, "lead-in"):
            await self.command("cue", action="reschedule", time=moment["time"], **args)
        later = (self.now + timedelta(seconds=70)).strftime("%H:%M")
        await self.command("cue", action="reschedule", time=later, **args)
        await self.advance(60)
        item = self.radio["queue"][0]["id"]
        self.assertNotEqual(item, old)
        await self.dj("claim", item=item)
        await self.command("cue", action="hold", **args)
        self.assertIsNone(self.radio["speaking"])
        await self.command("cue", action="go", **args)
        self.assertFalse(self.radio["queue"])
        self.assertEqual(self.radio["used"].count("moment-" + moment["id"]), 1)

    async def test_targeted_retry_after_speech_and_end_offline(self):
        await self.prepare_studio()
        tv = "media_player.display"
        config = {"devices": {tv: {}}, "looks": {"Show": {tv: {"source": "Console"}}}}
        await party.rooms.save(self.host, {"revision": self.host.state["revision"], "rooms": config})
        plan = self.host.state["plans"][self.plan]
        at = (self.now + timedelta(minutes=3)).replace(second=0)
        await self.command("save", id=self.plan, **{**plan, "moments": [
            {"name": "Toast", "trigger": "clock", "time": at.strftime("%H:%M"), "auto": True,
             "look": "Show", "speak": True, "audio": 5, "duration": 0}]})
        cue = "moment-" + self.host.state["plans"][self.plan]["moments"][0]["id"]
        await self.publish(cue)
        saved = self.host.state["plans"][self.plan]
        take = self.host.state["studios"][self.plan]["cards"][cue]["published"]
        muted = dict(saved["moments"][0], speak=False)
        await self.command("save", id=self.plan, **{**saved, "moments": [muted]})
        await self.command("save", id=self.plan, **saved)
        self.assertEqual(self.host.state["studios"][self.plan]["cards"][cue]["published"], take)
        await self.start_show()
        await self.advance(int((at - self.now).total_seconds()) - 5)
        item = self.radio["queue"][0]
        self.assertEqual(item["cue"], cue)
        await self.dj("claim", item=item["id"])
        await self.dj("done", item=item["id"])
        await self.advance(5)
        self.assertIn(tv, self.host.rooms.failures)
        sources = ["Home", "Console"]

        @callback
        def select(call):
            self.hass.states.async_set(tv, "on", {"source_list": sources, "source": call.data["source"]})

        self.hass.services.async_register("media_player", "select_source", select)
        self.hass.states.async_set(tv, "on", {"source_list": sources, "source": "Home"})
        self.room("retry", entity=tv)
        await self.advance(1)
        self.assertEqual(self.hass.states.get(tv).attributes["source"], "Console")
        self.assertFalse(self.radio["queue"])
        self.assertEqual(self.radio["used"].count(cue), 1)
        self.assertEqual(sum(e["kind"] == "moment" for e in self.events), 1)
        self.hass.states.async_set(tv, "unavailable")
        await self.advance(1)
        self.assertIn(tv, self.host.rooms.failures)
        await self.command("end")
        await self.advance(1)
        self.hass.states.async_set(tv, "on", {"source_list": sources, "source": "Console"})
        self.room("retry", entity=tv)
        await self.advance(1)
        self.assertEqual(self.hass.states.get(tv).attributes["source"], "Home")
        self.assertFalse(self.host.rooms.owned)

    async def test_shared_cue_and_competing_hosts(self):
        await self.prepare_hosts()
        await self.command("end")
        key, plan = next(iter(self.host.state["plans"].items()))
        await self.command("save", id=key, name="Party", activities=plan["activities"],
                           moments=[{"name": "Toast", "trigger": "start", "index": 0}])
        await self.command("start", id=key)
        await self.command("play", activity_id=self.game)
        await self.advance(1)
        self.assertEqual(len(self.sent), 2)
        hold = self.sent[0][1]["data"]["actions"][0]["action"]
        self.reply(hold, self.sent[0][0].removeprefix("mobile_app_"))
        await self.hass.async_block_till_done()
        state = self.host.snapshot(self.users["two"])
        self.assertNotIn("rooms", state)
        cue = state["live"]["cues"][0]
        self.assertEqual(cue["status"], "held")
        cmd = {"op": "cue", "session": state["live"]["session"], "revision": state["revision"],
               "cue": cue["id"], "action": "go"}
        results = await asyncio.gather(*(self.host.apply(cmd, user=self.users[u]) for u in ("one", "two")),
                                       return_exceptions=True)
        self.assertEqual(sum(isinstance(r, party.Conflict) for r in results), 1)
        await self.advance(1)
        self.assertEqual(sum(e["kind"] == "moment" for e in self.events), 1)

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

    async def studio(self, op, **fields):
        return await party.studio.handle(self.host, self.admin, {
            "op": op, "revision": self.host.state["revision"], "plan": self.plan, **fields,
        })

    async def prepare_studio(self, *, source="", quiet=False):
        self.admin = SimpleNamespace(id="one", is_admin=True, is_active=True)
        self.users = {"one": self.admin}
        self.now = datetime.now(UTC).replace(microsecond=0)
        self.enterContext(patch.object(party.dt_util, "now", side_effect=lambda: self.now))
        self.plan = await self.create()
        plan = self.host.state["plans"][self.plan]
        self.game = plan["activities"][0]["id"]
        await self.command("save", id=self.plan, **{**plan, "guests": [
            {"name": "Guest A", "note": "hidden", "source": "person.example", "on_air": True},
            {"name": "Guest B", "line": "unshared"},
        ], "moments": [{"name": "Toast", "time": (self.now + timedelta(minutes=3)).strftime("%H:%M")}]})
        self.guest = self.host.state["plans"][self.plan]["guests"][0]["id"]
        self.config = dict(party.studio.DEFAULT, mode="radio", presenter="Alex", engine="tts.test",
                           style="Slowly", voice="V1", rules="not for export", avoid="private topic",
                           joke="Setup", callback="Punchline", source=source,
                           quiet=[self.game] if quiet else [])
        self.stores = {}
        self.enterContext(patch.object(party.studio.Recordings, "store",
                                       side_effect=lambda k: self.stores.setdefault(k, MemoryStore())))
        self.calls = []

        async def synth(req):
            words = "".join([part async for part in req.message_gen])
            self.calls.append((words, req.options))

            async def chunks():
                yield b"OggS"
                yield b"test"

            return SimpleNamespace(data_gen=chunks())

        self.hass.states.async_set("tts.test", "unknown")
        self.engine = SimpleNamespace(default_language="en", supported_languages=["en"],
                                      supported_options=["voice", "style"], default_options={},
                                      async_get_supported_voices=lambda _: [party.studio.tts.Voice("V1", "First")],
                                      async_stream_tts_audio=synth)
        self.enterContext(patch.object(party.studio.tts, "get_engine_instance", return_value=self.engine))
        return (await self.studio("profile", profile=self.config))["sheet"]["cards"]

    async def publish(self, *cues):
        for cue in cues:
            result = await self.studio("upload", cue=cue, data=b64encode(b"OggSdemo").decode())
            take = result["sheet"]["cards"][cue]["takes"][-1]["id"]
            await self.studio("approve", cue=cue, take=take)
        await self.studio("publish")

    async def start_show(self):
        await self.command("start", id=self.plan)
        self.session = self.host.state["live"]["session"]

    async def dj(self, op, **fields):
        return await self.host.apply({"op": "dj_" + op, "session": self.session, **fields},
                                     user=self.admin)

    @property
    def radio(self):
        return self.host.state["live"]["radio"]

    async def test_private_audition_and_engine_options(self):
        cards = await self.prepare_studio()
        self.assertNotIn("Guest B", str(cards))
        self.assertNotIn("hidden", str(cards))
        self.assertNotIn("person.example", str(cards))
        spec = await self.studio("quote")
        self.assertFalse(self.calls)
        self.assertNotIn("not for export", str(spec))
        self.assertNotIn("private topic", str(spec))
        self.assertIn("Slowly", spec["options"]["style"])
        await self.studio("audition", reviewed=spec)
        self.assertEqual(self.calls, [(party.studio.SAMPLE, spec["options"])])
        self.assertFalse(self.events)
        self.assertFalse(self.stores)
        self.engine.supported_options = ["voice"]
        with self.assertRaises(party.Conflict):
            await self.studio("audition", reviewed=spec)
        spec = await self.studio("quote")
        await self.studio("audition", reviewed=spec)
        self.assertEqual(self.calls[-1], (party.studio.SAMPLE, {"voice": "V1"}))
        handler, _ = self.hass.data["websocket_api"]["ha_party/studio"]
        with self.assertRaises(Unauthorized):
            handler(self.hass, Mock(user=Mock(is_admin=False)), {"id": 1, "command": {"op": "open"}})
        self.assertNotIn("Slowly", str(self.host.snapshot(self.admin)))
        with self.assertRaises(ValueError):
            await self.studio("upload", cue="opening", data="!!")
        with self.assertRaises(ValueError):
            await self.studio("upload", cue="opening", data=b64encode(b"<html>").decode())

    async def test_interrupted_generation_concurrent_approval_and_failed_retake(self):
        await self.prepare_studio()
        review = await self.studio("review", cues=["opening", "welcome"])
        with self.assertRaises(party.Conflict):
            await self.studio("record", cue="opening", reviewed=review["welcome"])
        revision = self.host.state["revision"]
        results = await asyncio.gather(*[
            self.studio("record", cue="opening", reviewed=review["opening"], revision=revision)
            for _ in range(2)
        ], return_exceptions=True)
        self.assertEqual(sum(isinstance(r, party.Conflict) for r in results), 1)
        self.assertEqual(len(self.calls), 1)
        await party.async_unload_entry(self.hass, self.entry)
        await party.async_setup_entry(self.hass, self.entry)
        self.host = self.hass.data["ha_party"]
        cards = (await self.studio("open"))["sheet"]["cards"]
        self.assertFalse(cards["welcome"]["takes"])
        take = cards["opening"]["takes"][0]["id"]
        self.assertEqual((await self.studio("listen", cue="opening", take=take))["mime"], "audio/ogg")
        with self.assertRaises(ValueError):
            await self.studio("listen", cue="welcome", take=take)
        await self.studio("record", cue="welcome", reviewed=review["welcome"])
        rev = self.host.state["revision"]
        await self.studio("approve", cue="opening", take=take)
        with self.assertRaises(party.Conflict):
            await self.studio("publish", revision=rev)
        await self.studio("publish")
        self.engine.async_stream_tts_audio = AsyncMock(side_effect=TimeoutError)
        with self.assertRaises(ValueError):
            await self.studio("record", cue="opening", reviewed=review["opening"])
        cards = (await self.studio("open"))["sheet"]["cards"]
        self.assertEqual(cards["opening"]["published"], take)
        self.assertIsNone(cards["welcome"]["published"])
        await self.command("delete", id=self.plan)
        self.assertTrue(all(store.state is None for store in self.stores.values()))

    async def test_cue_scope_after_rename_duplicate_and_consent_withdrawal(self):
        await self.prepare_studio()
        guest, game = "guest-" + self.guest, "game-" + self.game
        await self.publish("opening", game, guest)
        plan = deepcopy(self.host.state["plans"][self.plan])
        plan["activities"][0]["name"] = "Dancing"
        plan["guests"][0]["on_air"] = False
        await self.command("save", id=self.plan, **plan)
        cards = (await self.studio("open"))["sheet"]["cards"]
        self.assertNotIn(guest, cards)
        self.assertTrue(cards[game]["review"])
        self.assertFalse(cards[game]["published"])
        self.assertTrue(cards["opening"]["published"])
        with self.assertRaises(ValueError):
            await self.studio("approve", cue=game, take=cards[game]["takes"][0]["id"])
        plan["name"] = "Another"
        plan["activities"][0].pop("id")
        await self.command("save", copy_from=self.plan, **plan)
        copy = next(k for k in self.host.state["plans"] if k != self.plan)
        sheet = (await self.studio("open", plan=copy))["sheet"]
        self.assertEqual(sheet["profile"]["presenter"], "Alex")
        self.assertFalse(sheet["cards"]["opening"]["takes"])
        self.assertNotIn(game, sheet["cards"])

    async def test_offline_playout_exclusive_claim_quiet_and_renamed_lineup(self):
        await self.prepare_studio()
        await self.publish("opening", "tie", "game-" + self.game)
        self.hass.states.async_set("tts.test", "unavailable")
        await self.start_show()
        item = self.radio["queue"][0]["id"]
        replies = await asyncio.gather(self.dj("claim", item=item), self.dj("claim", item=item),
                                       return_exceptions=True)
        self.assertEqual(sum(isinstance(r, party.Conflict) for r in replies), 1)
        self.assertEqual(sum(isinstance(r, dict) and r["mime"] == "audio/ogg" for r in replies), 1)
        self.assertNotIn("data", self.host.snapshot(self.admin)["live"]["radio"])
        await self.dj("done", item=item)
        await self.command("edit_tonight", session=self.session, activities=[
            {**self.host.state["live"]["activities"][0], "name": "Changed"}])
        await self.command("play", activity_id=self.game)
        self.assertFalse(self.radio["queue"])
        self.assertIn("changed", self.radio["notice"])
        await self.dj("tie")
        tie = self.radio["queue"][0]["id"]
        with self.assertRaises(party.Conflict):
            await self.dj("claim", item=tie)
        await self.advance(3)
        await self.dj("claim", item=tie)
        await self.dj("mode", mode="quiet")
        self.assertIsNone(self.radio["speaking"])
        await self.command("finish")
        await self.dj("mode", mode="on")
        self.assertFalse(self.radio["queue"])
        self.assertFalse(self.calls)

    async def test_quiet_welcome_departure_and_scheduled_moment(self):
        cards = await self.prepare_studio(quiet=True)
        moment = next(k for k in cards if k.startswith("moment-"))
        await self.publish("guest-" + self.guest, moment)
        await self.start_show()
        await self.command("play", activity_id=self.game)
        await self.command("check_in", session=self.session, ids=[self.guest])
        prompt, = self.host.state["live"]["prompts"]
        await self.command("answer", session=self.session, activity=self.game, prompt=prompt, choice="now")
        self.assertFalse(self.host.snapshot(self.admin)["live"]["radio"]["ready"])
        await self.command("finish")
        self.assertTrue(self.host.snapshot(self.admin)["live"]["radio"]["ready"])
        item = self.radio["queue"][0]["id"]
        await self.command("leave", session=self.session, ids=[self.guest])
        with self.assertRaises(party.Conflict):
            await self.dj("claim", item=item)
        await self.advance(180)
        self.assertEqual(self.radio["queue"][0]["cue"], moment)
        await self.advance(61)
        self.assertFalse(self.radio["queue"])
        for private in ("hidden", "person.example", "Slowly", "private topic", "take"):
            self.assertNotIn(private, str(self.events))

    async def test_track_boundaries_callback_and_restart(self):
        await self.prepare_studio(source="media_player.example")
        await self.publish("opening", "joke", "callback")

        def track(title):
            self.hass.states.async_set("media_player.example", "playing", {"media_title": title})

        track("First")
        await self.start_show()
        await self.advance(90)
        self.assertEqual(self.radio["queue"][0]["cue"], "opening")
        self.assertFalse(self.host.snapshot(self.admin)["live"]["radio"]["ready"])
        track("Second")
        await self.hass.async_block_till_done()
        self.assertTrue(self.host.snapshot(self.admin)["live"]["radio"]["ready"])
        for expected in ("opening", "joke"):
            self.assertEqual(self.radio["queue"][0]["cue"], expected)
            item = self.radio["queue"][0]["id"]
            await self.dj("claim", item=item)
            await self.dj("done", item=item)
            if expected == "opening":
                await self.advance(241)
                track("Third")
                await self.hass.async_block_till_done()
        await party.async_unload_entry(self.hass, self.entry)
        await party.async_setup_entry(self.hass, self.entry)
        self.host = self.hass.data["ha_party"]
        await self.advance(241)
        track("Fourth")
        await self.hass.async_block_till_done()
        self.assertEqual(self.radio["queue"][0]["cue"], "callback")
        await self.dj("mode", mode="essentials")
        self.assertFalse(self.radio["queue"])

    async def test_skipped_setup_never_triggers_callback(self):
        await self.prepare_studio()
        await self.publish("joke", "callback", "link")
        await self.start_show()
        await self.dj("next")
        self.assertEqual(self.radio["queue"][0]["cue"], "joke")
        await self.dj("skip", item=self.radio["queue"][0]["id"])
        await self.dj("next")
        self.assertEqual(self.radio["queue"][0]["cue"], "link")

    async def test_oneoff_preview_bound_to_session_and_account(self):
        await self.prepare_studio()
        await self.start_show()
        params = {"text": "Surprise!", "session": self.session}
        spec = await self.studio("quote", **params)
        preview = await self.studio("audition", reviewed=spec, **params)
        other = SimpleNamespace(id="other", is_admin=True, is_active=True)
        with self.assertRaises(party.Conflict):
            await self.host.apply({"op": "dj_say", "preview": preview["preview"],
                                   "session": self.session}, user=other)
        await self.dj("say", preview=preview["preview"])
        clip = await self.dj("claim", item=self.radio["queue"][0]["id"])
        self.assertEqual(clip["data"], preview["data"])
        await self.advance(56)
        self.assertIsNone(self.radio["speaking"])
        with self.assertRaises(party.Conflict):
            await self.dj("say", preview=preview["preview"])
        self.assertNotIn("Surprise!", str(self.store.state))
        self.assertEqual(len(self.calls), 1)
