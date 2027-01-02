"""Run the real host and DJ against a simulated Music Assistant push cache."""

import asyncio
import importlib.util
import unittest
from base64 import b64decode, b64encode
from copy import deepcopy
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Object
from unittest.mock import AsyncMock, Mock, patch

import test_component

if importlib.util.find_spec("homeassistant"):
    from aiohttp import web
    from homeassistant.core import HomeAssistant

    from custom_components import ha_party as party
    from custom_components.ha_party import audio, music, studio


GROUP = "media_player.band"
ROOMS = ["media_player.room_" + str(n) for n in range(4)]
IDS = {GROUP: "band", **dict(zip(ROOMS, "abcd", strict=True))}
PLAN = {
    "mode": "current", "target": GROUP, "keep": True,
    "rooms": {room: {"level": n, "limit": n + 10, "boost": 40}
              for room, n in zip(ROOMS, [10, 20, 30, 40], strict=True)},
}


class FakeMA:
    def __init__(self, hass):
        self.hass = hass
        self.listener = None
        self.calls = []
        self.requests = ["first"]
        self.q = Object(queue_id="dynamic", active=True, available=True, state="playing",
                        items=1, current_item=Object(queue_item_id="first"), next_item=None,
                        elapsed_time=37)
        self.devices = {}
        for entity, key in IDS.items():
            self.devices[key] = Object(
                player_id=key, type="group" if entity == GROUP else "player", available=True,
                volume_level=PLAN["rooms"].get(entity, {}).get("level"), volume_muted=False,
                active_source="dynamic", playback_state="idle", active_group=None, synced_to=None,
                group_members=list("abc") if entity == GROUP else [], static_group_members=[],
                supported_features={"set_members"},
            )
            self.push(entity)
        self.players = Object(get=self.devices.get, volume_set=self.volume,
                              set_members=self.members, play_announcement=AsyncMock())
        self.player_queues = Object(get=lambda key: self.q if key == self.q.queue_id else None,
                                    pause=self.pause, play=self.play, stop=self.stop)
        self.config = Object(get_player_config_value=AsyncMock(return_value="none"))
        self.send_command = AsyncMock()

    def subscribe(self, listener, events):
        self.listener = listener
        return lambda: setattr(self, "listener", None)

    def push(self, entity=GROUP):
        player = self.devices[IDS[entity]]
        state = self.q.state if entity == GROUP else player.playback_state
        self.hass.states.async_set(entity, state if player.available else "unavailable", {
            "active_queue": player.active_source, "mass_player_type": player.type,
            "volume_level": (player.volume_level or 0) / 100, "supported_features": 4,
            "group_members": list(player.group_members), "media_title": self.q.current_item.queue_item_id,
        })

    async def pause(self, key):
        self.calls.append(("pause", key))
        self.q.state = "paused"
        self.push()

    async def play(self, key):
        self.calls.append(("play", key))
        self.q.state = "playing"
        self.push()

    async def stop(self, key):
        self.calls.append(("stop", key))
        self.q.state = "idle"
        self.push()

    async def volume(self, key, level):
        self.calls.append(("volume", key, level))
        self.devices[key].volume_level = level
        self.push(next(e for e in ROOMS if IDS[e] == key))

    async def members(self, key, player_ids_to_add=(), player_ids_to_remove=()):
        self.calls.append(("members", key, player_ids_to_add, player_ids_to_remove))
        members = self.devices[key].group_members
        for room in player_ids_to_remove:
            members.remove(room)
        members.extend(player_ids_to_add)
        self.push()


@unittest.skipUnless(importlib.util.find_spec("homeassistant"), "Requires Home Assistant")
class MusicTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hass = HomeAssistant(self.enterContext(TemporaryDirectory()))
        self.addCleanup(self.hass.import_executor.shutdown)
        self.hass.http = Mock(async_register_static_paths=AsyncMock())
        await party.async_setup(self.hass, {})
        self.store = test_component.MemoryStore()
        self.admin = Object(is_active=True, is_admin=True, id="host")
        self.ma = FakeMA(self.hass)
        self.connect = self.enterContext(patch.object(music, "connect", return_value=(self.ma, IDS)))
        self.enterContext(patch.object(audio, "async_sign_path", side_effect=lambda h, p, *a, **kw:
                                       p + "?authSig=fixture"))
        self.enterContext(patch.object(audio, "get_url", return_value="http://example.invalid"))
        self.reload()

    def reload(self):
        self.host = party.Host(self.hass, self.store, deepcopy(self.store.state) or party.empty_state(), "test")
        self.hass.data["ha_party"] = self.host
        self.music = self.host.music

    async def asyncTearDown(self):
        await self.host.close()
        await self.hass.async_block_till_done()

    async def command(self, op, **data):
        await self.host.apply({"op": op, "revision": self.host.state["revision"], **data}, user=self.admin)
        await self.hass.async_block_till_done()

    async def prepare(self, **settings):
        await self.command("save", name="Party", moments=[], music={**PLAN, **settings},
                           activities=[{"name": name, "minutes": 20, "short": 5,
                                        "priority": "must", "sound": "pause"} for name in ("A", "B")])
        self.plan = next(iter(self.host.state["plans"]))
        self.a, self.b = [r["id"] for r in self.host.state["plans"][self.plan]["activities"]]

    async def start(self, **settings):
        await self.prepare(**settings)
        await self.command("start", id=self.plan)
        self.session = self.host.state["live"]["session"]

    async def control(self, op, **data):
        return await self.music.control({"op": op, "session": self.session, **data})

    @property
    def levels(self):
        return [self.ma.devices[k].volume_level for k in "abcd"]

    async def test_live_queue_keeps_requests_across_two_rounds(self):
        await self.start()
        self.assertEqual(self.ma.calls, [])
        await self.command("play", activity_id=self.a)
        self.ma.requests.append("request")
        self.ma.q.items += 1
        self.ma.q.next_item = Object(queue_item_id="request")
        self.ma.listener(Object(object_id="dynamic"))
        await self.command("play", activity_id=self.b)
        self.assertEqual(self.ma.calls, [("pause", "dynamic")])
        await self.command("finish")
        self.assertEqual(self.ma.calls, [("pause", "dynamic"), ("play", "dynamic")])
        self.assertEqual(self.ma.requests, ["first", "request"])
        self.assertEqual(self.ma.q.elapsed_time, 37)
        self.assertEqual(self.music.view()["count"], 2)

    async def test_paused_idle_and_end_never_resume(self):
        await self.start()
        for state in ("paused", "idle"):
            self.ma.q.state = state
            self.ma.push()
            await self.command("play", activity_id=self.a)
            await self.command("finish")
        self.ma.q.state = "playing"
        self.ma.push()
        await self.command("play", activity_id=self.b)
        await self.command("end")
        self.assertEqual(self.ma.calls, [("pause", "dynamic")])

    async def test_source_item_seek_and_manual_takeover(self):
        await self.start()
        for kind in ("source", "item", "seek", "takeover"):
            self.ma.q.state = "playing"
            self.ma.push()
            await self.command("play", activity_id=self.a)
            self.assertIsNotNone(self.music.run.held)
            if kind == "source":
                self.ma.devices["band"].active_source = "other"
                self.ma.push()
                self.ma.devices["band"].active_source = "dynamic"
                self.ma.push()
            elif kind == "item":
                self.ma.q.current_item.queue_item_id = "replacement"
            elif kind == "seek":
                self.ma.q.elapsed_time += 20
            else:
                await self.control("resume")
                await self.control("pause")
            await self.command("finish")
            self.assertEqual(self.ma.q.state, "paused")

    async def test_removal_restart_and_explicit_rejoin(self):
        await self.start()
        await self.control("leave", entity=ROOMS[1])
        await self.command("play", activity_id=self.a)
        await self.host.close()
        self.assertIsNone(self.ma.listener)
        self.reload()
        await self.host.wake()
        await self.command("finish")
        self.assertEqual(self.ma.devices["band"].group_members, ["a", "c"])
        self.assertEqual(self.ma.q.state, "paused")
        await self.control("join", entity=ROOMS[1])
        await self.control("rejoin", entity=ROOMS[2])
        self.assertCountEqual(self.ma.devices["band"].group_members, "abc")
        self.assertEqual([c[0] for c in self.ma.calls], ["members", "pause", "members", "members", "members"])

    async def test_presets_once_quiet_join_and_fixed_member(self):
        self.ma.devices["a"].volume_level = 5
        await self.start(keep=False)
        self.assertEqual(self.levels, [10, 20, 30, 40])
        await self.control("level", entity=ROOMS[0], level=9)
        await self.control("join", entity=ROOMS[3], level=8)
        self.assertEqual(self.ma.calls[-2:], [("volume", "d", 8), ("members", "band", ["d"], ())])
        self.ma.devices["band"].static_group_members = ["c"]
        with self.assertRaisesRegex(music.Unavailable, "fixed"):
            await self.control("check", entity=ROOMS[2])
        with self.assertRaisesRegex(music.Unavailable, "fixed"):
            await self.control("leave", entity=ROOMS[2])
        await self.host.close()
        self.reload()
        await self.host.wake()
        await self.hass.async_block_till_done()
        self.assertEqual(self.levels, [9, 20, 30, 8])
        self.ma.players.play_announcement.assert_not_awaited()

    async def test_queue_only_takeover_and_client_replacement_disarm_resume(self):
        await self.start()
        await self.command("play", activity_id=self.a)
        self.ma.q.state = "playing"
        self.ma.listener(Object(object_id="dynamic"))
        self.ma.q.state = "paused"
        await self.command("finish")
        self.ma.q.state = "playing"
        self.ma.push()
        await self.command("play", activity_id=self.b)
        other = FakeMA(self.hass)
        other.q.state = "paused"
        other.push()
        self.connect.return_value = other, IDS
        await self.command("finish")
        self.assertFalse(other.calls)
        self.assertEqual(self.ma.calls, [("pause", "dynamic"), ("pause", "dynamic")])

    async def test_optional_provider_and_scoped_controls(self):
        self.connect.side_effect = music.Unavailable(music.OFFLINE)
        await self.start()
        self.assertIn("unavailable", self.music.view()["notice"])
        await self.command("play", activity_id=self.a)
        self.assertTrue(self.host.state["live"]["current"]["due"])
        handler, _ = self.hass.data["websocket_api"]["ha_party/music"]
        with self.assertRaises(party.Unauthorized):
            handler(self.hass, Mock(user=Object(is_admin=False)), {"id": 1, "command": {}})
        with self.assertRaises(party.Conflict):
            await self.control("pause", session="old")
        await self.command("finish")
        self.assertFalse(self.ma.calls)

    async def test_playlist_start_once_and_conditional_stop(self):
        async def playlist(call):
            self.assertEqual(call.data["enqueue"], "replace")
            self.ma.calls.append(("playlist", call.data["media_id"]))
            self.ma.q.current_item.queue_item_id += "_new"
            self.ma.push()

        self.hass.services.async_register("music_assistant", "play_media", playlist)
        await self.start(mode="playlist", playlist="Example", stop=True)
        await self.host.wake()
        await self.command("end")
        self.assertEqual(self.ma.calls, [("playlist", "Example"), ("stop", "dynamic")])
        self.ma.q.state = "playing"
        await self.command("start", id=self.plan)
        self.ma.q.current_item.queue_item_id = "manual"
        self.ma.push()
        await self.command("end")
        self.assertEqual(self.ma.calls[-1], ("playlist", "Example"))

    async def test_qr_is_local_on_demand_and_queue_bound(self):
        await self.start()
        link = "https://example.invalid/?join=example"
        self.ma.send_command.side_effect = [
            "other", "dynamic", link, "dynamic", "dynamic", link + "&admin=yes",
            "dynamic", link, "switched",
        ]
        with self.assertRaises(music.Unavailable):
            await self.control("share")
        self.ma.send_command.assert_awaited_once_with("party/player")
        result = await self.control("share")
        self.assertEqual(result["link"], link)
        self.assertTrue(result["qr"].startswith("data:image/png;base64,"))
        self.assertNotIn(link, str(self.store.state) + str(self.host.snapshot(self.admin)))
        with self.assertRaises(music.Unavailable):
            await self.control("share")
        with self.assertRaises(music.Unavailable):
            await self.control("share")

    async def test_one_group_call_limits_manual_changes_and_signed_fetch(self):
        await self.start()
        seen = []

        async def send(key, url, pre_announce):
            job = self.music.active
            seen.append((key, self.levels, pre_announce))
            request = Object(app={audio.KEY_HASS: self.hass}, query={"authSig": "fixture"}, method="GET")
            fake = {audio.KEY_HASS_USER: Object(system_generated=True, is_active=True)}
            request = type("Request", (dict,), vars(request))(fake)
            view = audio.AudioView()
            with self.assertRaises(web.HTTPNotFound):
                await view.get(request, "wrong")
            response = await view.get(request, job.key)
            seen.append(response.body[:4])
            job.start -= 10
            await self.ma.volume("b", 11)
            await self.control("level", entity=ROOMS[2], level=40)
            with self.assertRaises(music.Unavailable):
                await self.control("level", entity=ROOMS[0], level=99)
            self.request, self.key = request, job.key

        self.ma.players.play_announcement.side_effect = send
        await self.music.announce(music.Route(self.hass, self.music.run.config), audio.chime(), lambda: True)
        self.assertEqual(seen, [("band", [14, 28, 40, 40], False), b"RIFF"])
        self.assertEqual(self.levels, [10, 11, 40, 40])
        with self.assertRaises(web.HTTPNotFound):
            await audio.AudioView().get(self.request, self.key)

    async def test_dropout_control_and_failed_or_cancelled_restore(self):
        await self.start()
        self.ma.devices["b"].available = False
        self.ma.push(ROOMS[1])
        await self.control("level", entity=ROOMS[0], level=12)
        with self.assertRaises(music.Unavailable):
            await self.control("level", entity=ROOMS[0], level=21)
        route = music.Route(self.hass, self.music.run.config)
        for error in (OSError, asyncio.CancelledError):
            self.music.quiet_until = 0
            self.ma.players.play_announcement.side_effect = error
            with self.assertRaises(error):
                await self.music.announce(route, audio.chime(), lambda: True)
            self.assertIsNone(self.music.active)
            self.assertEqual(self.levels, [12, 20, 30, 40])
        self.ma.devices["b"].available = True
        self.ma.push(ROOMS[1])
        self.assertTrue(next(r for r in self.music.view()["rooms"] if r["id"] == ROOMS[1])["online"])
        self.assertFalse(any(c[1] == "b" for c in self.ma.calls))

    async def test_sound_check_strategy_and_activity_clip(self):
        await self.prepare()
        check = {"op": "check", "music": PLAN, "entity": ROOMS[1], "revision": 1}
        self.ma.config.get_player_config_value.return_value = "absolute"
        with self.assertRaisesRegex(music.Unavailable, "strategy"):
            await self.music.control(check)
        self.ma.config.get_player_config_value.return_value = "none"
        with patch.object(audio.Fetch, "send", new_callable=AsyncMock) as send:
            await self.music.control(check)
            send.assert_awaited_once_with(self.ma, "b")
            self.assertEqual(self.levels, [10, 20, 30, 40])
            await self.command("start", id=self.plan)
            await self.command("play", activity_id=self.a)
            session = self.host.state["live"]["session"]
            clip = {"mime": "audio/wav", "data": b64encode(audio.chime()[0]).decode()}
            await self.music.activity_clip(session, self.a, clip)
            self.assertEqual(send.await_args.args[-1], "band")
            await self.command("finish")
            with self.assertRaises(party.Conflict):
                await self.music.activity_clip(session, self.a, clip)

    async def test_anonymous_round_replay_scoring_and_unavailable_clip(self):
        stores = {}
        self.enterContext(patch.object(studio.Recordings, "store",
            side_effect=lambda k: stores.setdefault(k, test_component.MemoryStore())))

        async def manage(op, **kwargs):
            return await party.library.manage(self.host, self.admin,
                dict(op=op, revision=self.host.state["revision"], **kwargs))

        async def play(output, **kwargs):
            return await party.library.excerpt(self.host, self.admin, {
                "revision": self.host.state["revision"], "output": output, **context, **kwargs,
            })

        source = ('{"name":"Round","kind":"music","items":['
                  '{"artist":"Opaque artist","title":"Opaque title"},'
                  '{"artist":"Unplayed","title":"Private"}]}')
        bank = (await manage("import", source=source))["bank"]
        with self.assertRaises(ValueError):
            await manage("upload", bank=bank, number=1, data=b64encode(b"ID3bad").decode())
        raw = audio.chime()[0]
        tagged = raw + b"Opaque title"
        await manage("upload", bank=bank, number=1, data=b64encode(tagged).decode())
        self.assertEqual((await manage("check", bank=bank))["missing"], [2])
        await self.prepare()
        plan = deepcopy(self.host.state["plans"][self.plan])
        plan["activities"][0].update(sound="keep", game={
            "kind": "music", "bank": bank, "questions": 2, "scoring": "individual",
            "artist": 2, "title": 3,
        })
        await self.command("save", id=self.plan, **plan)
        await self.command("start", id=self.plan)
        await self.command("play", activity_id=self.a)
        context = {"session": self.host.state["live"]["session"], "activity": self.a}
        await self.command("game", action="next", **context)
        view = self.host.snapshot(self.admin)
        question = view["live"]["game"]["question"]
        self.assertNotIn("Opaque", str(view))
        self.assertNotIn(next(iter(stores)), str(view))
        self.assertEqual(self.ma.q.state, "paused")
        with self.assertRaises(party.Conflict):
            await play("browser", question="next")
        here = await play("browser", question=question)
        self.assertEqual(b64decode(here["data"]), raw)
        self.ma.requests.append("guest")
        with patch.object(audio.Fetch, "send", autospec=True) as send:
            for _ in range(2):
                await play("rooms", question=question)
                job, client, target = send.call_args.args
                self.assertEqual((job.raw, client, target), (raw, self.ma, "band"))
                self.assertNotIn("Opaque", job.url)
            self.assertEqual(send.await_count, 2)
        self.assertEqual(self.levels, [10, 20, 30, 40])
        await self.command("game", action="reveal", **context)
        self.assertEqual(self.host.snapshot(self.admin)["live"]["game"]["answer"], "Opaque artist · Opaque title")
        await self.command("game", action="add", name="A", **context)
        for part in ("artist", "title"):
            await self.command("game", action="award", name="A", part=part, **context)
        self.assertEqual(self.host.snapshot(self.admin)["live"]["game"]["scores"], {"A": 5})
        await self.command("game", action="undo", **context)
        await self.command("game", action="next", **context)
        game = self.host.snapshot(self.admin)["live"]["game"]
        self.assertEqual(game["scores"], {"A": 2})
        self.assertFalse(game["audio"])
        with self.assertRaises(party.Conflict):
            await play("rooms", question=question)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            await play("browser", question=game["question"])
        await self.command("game", action="skip", **context)
        await self.command("finish")
        self.assertEqual(self.ma.q.state, "playing")
        self.assertEqual(self.ma.q.elapsed_time, 37)
        self.assertEqual(self.ma.requests, ["first", "guest"])
        await self.command("end")
        await self.command("delete", id=self.plan)
        await manage("remove", bank=bank)
        self.assertIsNone(next(iter(stores.values())).state)

    async def test_room_dj_only_after_boundary_and_no_browser_race(self):
        await self.prepare(speakers=True)
        state = self.host.state
        state["studios"] = {self.plan: {"profile": dict(studio.DEFAULT, mode="radio"),
            "cards": {"opening": {"published": "published", "label": "Opening"}}}}
        clip = {"mime": "audio/wav", "data": b64encode(audio.chime()[0]).decode()}
        self.host.recordings.read = AsyncMock(return_value=clip)
        with patch.object(audio.Fetch, "send", new_callable=AsyncMock) as send:
            await self.command("start", id=self.plan)
            live = self.host.state["live"]
            send.assert_not_awaited()
            with self.assertRaises(PermissionError):
                await self.command("dj_claim", session=live["session"], item=live["radio"]["queue"][0]["id"])
            self.ma.q.current_item.queue_item_id = "second"
            self.ma.push()
            await self.hass.async_block_till_done()
            await self.host.wake()
            send.assert_awaited_once_with(self.ma, "band")
            self.assertEqual(self.host.state["live"]["radio"]["used"], ["opening"])
            self.assertNotIn("fixture", str(self.store.state))
