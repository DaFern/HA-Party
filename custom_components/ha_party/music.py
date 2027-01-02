"""Optional Music Assistant routing. The live MA queue is the only playlist."""

import asyncio
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import segno
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import audio, radio
from .director import Conflict, activity_sound, music_settings

MA = "music_assistant"
OFFLINE = "Music Assistant unavailable. Check the integration and selected player."
UNCERTAIN = "Playback changed or could not be verified. Check the player before resuming."
STRATEGY = "Set announcement volume strategy to None in Music Assistant for each room."


class Unavailable(ValueError):
    """Safe, actionable error for the host. Never forward MA exceptions or URLs."""


def connect(hass, target):
    registry = er.async_get(hass)
    row = registry.async_get(target)
    if not row or row.platform != MA or not row.config_entry_id:
        raise Unavailable(OFFLINE)
    entry = hass.config_entries.async_get_entry(row.config_entry_id)
    client = getattr(getattr(entry, "runtime_data", None), "mass", None)
    if not client or not client.connection.connected:
        raise Unavailable(OFFLINE)
    ids = {e.entity_id: e.unique_id for e in er.async_entries_for_config_entry(
        registry, row.config_entry_id
    ) if e.platform == MA and e.domain == "media_player" and not e.disabled_by}
    return client, ids


def item_id(item):
    return item and item.queue_item_id


class Route:
    """Resolve the current group at use time, including newly joined rooms."""

    def __init__(self, hass, config):
        self.hass, self.config = hass, config
        self.target = config["target"]
        self.client, self.ids = connect(hass, self.target)
        self.root = self.player(self.target)
        if (self.root.type not in ("group", "player") or self.root.synced_to or self.root.active_group
                or self.root.type == "player" and set(self.root.group_members) - {self.root.player_id}):
            raise Unavailable("Select the group or an independent Music Assistant player.")
        self.group = self.root.type == "group"
        # MA only addresses the leader for announcements to an ad-hoc sync set.
        self.dynamic = self.group and "set_members" in self.root.supported_features

    def player(self, entity):
        player = self.client.players.get(self.ids[entity]) if entity in self.ids else None
        state = self.hass.states.get(entity)
        if not player or not player.available or not state or state.state in ("unknown", "unavailable"):
            raise Unavailable(OFFLINE)
        return player

    def members(self):
        root = self.player(self.target)
        members = set(root.group_members)
        if not self.group:
            members.add(root.player_id)
        return {e for e, key in self.ids.items() if key in members}

    def level(self, entity):
        state = self.hass.states.get(entity)
        player = self.player(entity)
        if (player.type != "player" or player.volume_level is None or
                not state.attributes.get("supported_features", 0) & MediaPlayerEntityFeature.VOLUME_SET):
            raise Unavailable("This room has no independent volume control.")
        return player.volume_level

    def preset(self, entity):
        return self.config["rooms"].get(entity, {"limit": 100, "boost": 0})

    def queue(self):
        root = self.player(self.target)
        q = root.active_source and self.client.player_queues.get(root.active_source)
        if not q or not q.active or not q.available or root.active_group or root.synced_to:
            raise Unavailable("No active Music Assistant queue. Start music in Music Assistant.")
        return q

    def identity(self):
        q = self.queue()
        if not item_id(q.current_item):
            raise Unavailable(UNCERTAIN)
        return q.queue_id, item_id(q.current_item)

    def view(self):
        members = self.members()
        rooms = []
        for entity, key in self.ids.items():
            player = self.client.players.get(key)
            member = entity in members
            if not member and (not player or player.type != "player" or not self.dynamic):
                continue
            state = self.hass.states.get(entity)
            try:
                level = self.level(entity)
            except Unavailable:
                level = None
            online = bool(player and player.available and state
                          and state.state not in ("unavailable", "unknown"))
            fixed = entity == self.target or key in self.root.static_group_members
            rooms.append({"id": entity, "name": state.name if state else entity,
                          "check": not self.group or self.dynamic and not fixed,
                          "member": member, "online": online, "level": level,
                          "limit": self.preset(entity)["limit"],
                          "toggle": online and self.dynamic and not fixed and
                          (member or not (player.active_group or player.synced_to
                                          or player.group_members or player.playback_state == "playing"))})
        state = self.hass.states.get(self.target)
        try:
            q = self.queue()
            playback = str(q.state)
            count = q.items
        except Unavailable:
            playback, count = "idle", None
        return {"name": state.name, "title": state.attributes.get("media_title") or "",
                "playback": playback, "count": count, "dynamic": self.dynamic,
                "rooms": sorted(rooms, key=lambda r: (not r["member"], r["name"]))}

    async def volume(self, entity, value):
        if type(value) is not int or not 0 <= value <= self.preset(entity)["limit"]:
            raise Unavailable("Choose a level within the room limit.")
        self.level(entity)
        async with asyncio.timeout(4):
            await self.client.players.volume_set(self.ids[entity], value)
            await confirmed(lambda: self.level(entity) == value)

    async def membership(self, entity, op, valid, level=None):
        rooms = self.view()["rooms"]
        room = next((r for r in rooms if r["id"] == entity), None)
        if not room or not room["toggle"] or room["member"] != (op != "join"):
            raise Unavailable("Check the room in Music Assistant. Group membership changed or is fixed.")
        if op != "join" and not any(
            r["member"] and r["online"] and r["id"] != entity for r in rooms
        ):
            raise Unavailable("Keep at least one room in the group.")
        key = self.ids[entity]
        if op == "join" and level is not None:
            await self.volume(entity, level)
        if op != "join":
            await self.client.players.set_members(self.root.player_id, player_ids_to_remove=[key])
            await confirmed(lambda: entity not in self.members())
        if op == "rejoin":
            await confirmed(lambda: not self.player(entity).active_group
                            and not self.player(entity).synced_to
                            and self.player(entity).playback_state != "playing")
        if op != "leave" and valid():
            player = self.player(entity)
            if (player.active_group or player.synced_to or player.group_members
                    or player.playback_state == "playing" or entity in self.members()):
                raise Unavailable("Room still busy. Check Music Assistant before joining.")
            if self.preset(entity)["limit"] < 100 and self.level(entity) > self.preset(entity)["limit"]:
                raise Unavailable("Lower the room volume to its limit before joining.")
            await self.client.players.set_members(self.root.player_id, player_ids_to_add=[key])
            await confirmed(lambda: entity in self.members())

    async def share(self):
        queue = self.queue().queue_id
        if await self.client.send_command("party/player") != queue:
            raise Unavailable("Select this queue in Music Assistant’s Party plugin first.")
        url = await self.client.send_command("party/url")
        if not isinstance(url, str) or len(url) > 512:
            raise Unavailable("Enable guest access in Music Assistant’s Party plugin.")
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.fragment or parts.path != "/"
                or not url.isprintable() or "\\" in url or " " in url
                or not query.get("join", [""])[0] or set(query) - {"join", "remote_id"}
                or any(len(v) != 1 for v in query.values())
                or await self.client.send_command("party/player") != queue
                or self.queue().queue_id != queue):
            raise Unavailable("Guest link unavailable. Check Music Assistant’s Party plugin.")
        # Encode locally; never persist, dispatch or send the guest link to an external QR service.
        return await self.hass.async_add_executor_job(
            lambda: {"link": url, "qr": segno.make_qr(url).png_data_uri(scale=6)}
        )


async def confirmed(predicate):
    """Wait briefly for MA's push cache to confirm a command, never resend it."""
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(0.1)


@dataclass
class Run:
    """Playback authority is ephemeral: restart can never confer permission to play."""

    session: str
    config: dict
    notice: str = ""
    held: tuple | None = None
    owned: tuple | None = None
    expected: str | None = None
    next_item: str | None = None
    client: object = None

    def release(self):
        self.held = self.owned = self.expected = None

    def observe(self, route, old, new, announcing=False):
        if not self.held and not self.owned:
            return
        try:
            identity = route.identity()
            q = route.queue()
            media = getattr(route.root, "current_media", None)
            if (announcing and route.client is self.client
                    and getattr(media, "media_type", None) == "announcement"
                    and identity == (self.held or self.owned)[:2]
                    and q.state == ("paused" if self.held else "playing")):
                return  # The renderer is busy but the underlying queue is unchanged.
            if (route.client is not self.client or not old or not new
                    or old.attributes.get("active_queue") != new.attributes.get("active_queue")
                    or old.attributes.get("source") != new.attributes.get("source")
                    or new.state not in ("playing", "paused")):
                self.release()
            elif self.expected:
                if identity != (self.held or self.owned)[:2]:
                    self.release()
            elif self.held:
                if (new.state != "paused" or q.state != "paused" or identity != self.held[:2]
                        or abs(q.elapsed_time - self.held[2]) > 1):
                    self.release()
            elif q.state != "playing" or new.state != "playing" or identity[0] != self.owned[0]:
                self.release()
            elif identity != self.owned:
                # Follow only the next known queue item, not replacement playback.
                if identity[1] == self.next_item:
                    self.owned = identity
                else:
                    self.release()
            self.next_item = item_id(q.next_item)
        except (Unavailable, AttributeError, KeyError, TypeError):
            self.release()


class Music:
    """Serialise audio separately so slow speakers never hold the Director lock."""

    def __init__(self, host, publish):
        self.host, self.hass, self.publish = host, host.hass, publish
        self.run = self.active = self.claim = None
        self.overrides = set()
        self.lock = asyncio.Lock()
        self.tasks = set()
        self.quiet_until = 0
        self.stop = self.unsubscribe = self.watched = None

    def spawn(self, coro):
        task = self.hass.async_create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def close(self):
        if self.stop:
            self.stop()
        self.watch_queue(None)
        self.run = self.active = None
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def watch_queue(self, run):
        """Requests can change the queue without changing HA's player state."""
        client = None
        if run:
            try:
                client, _ = connect(self.hass, run.config["target"])
            except (Unavailable, AttributeError, KeyError, RuntimeError, TypeError):
                run.release()
        if self.watched is client:
            return
        if self.unsubscribe:
            try:
                self.unsubscribe()
            except (ValueError, RuntimeError):
                pass  # MA may already have unloaded.
            self.unsubscribe = None
        self.watched = client
        if not client or not hasattr(client, "subscribe"):
            return

        @callback
        def queue_changed(event):
            if self.run is not run or self.watched is not client:
                return
            try:
                route = Route(self.hass, run.config)
                if event.object_id != route.queue().queue_id:
                    return
                state = self.hass.states.get(route.target)
                run.observe(route, state, state, bool(self.active))
            except (Unavailable, AttributeError, KeyError, TypeError, RuntimeError):
                run.release()
            self.publish()

        try:
            self.unsubscribe = client.subscribe(queue_changed, ("queue_updated", "queue_items_updated"))
        except Exception:  # noqa: BLE001 - incompatible clients still have HA state updates
            run.release()

    def view(self):
        if not self.run:
            return None
        try:
            return {**Route(self.hass, self.run.config).view(), "notice": self.run.notice}
        except Unavailable as err:
            return {"notice": str(err), "rooms": []}
        except (AttributeError, KeyError, TypeError, RuntimeError):
            return {"notice": OFFLINE, "rooms": []}

    @callback
    def changed(self, event):
        run = self.run
        entity = event.data["entity_id"]
        if not run or not entity.startswith("media_player."):
            return
        old, new = event.data["old_state"], event.data["new_state"]
        if entity == run.config["target"]:
            self.watch_queue(run)
            try:
                run.observe(Route(self.hass, run.config), old, new, bool(self.active))
            except (Unavailable, AttributeError, KeyError, TypeError, RuntimeError):
                run.release()
        elif not any(s and s.attributes.get("mass_player_type") for s in (old, new)):
            return
        fields = ("media_title", "active_queue", "group_members", "volume_level")
        if (not old or not new or old.state != new.state
                or any(old.attributes.get(k) != new.attributes.get(k) for k in fields)):
            self.publish()

    def sync(self, previous):
        state = self.host.state
        live = state["live"]
        if not live:
            if run := self.run:
                self.run = None
                self.stop()
                self.stop = None
                self.watch_queue(None)
                self.spawn(self.automatic(run, "end"))
            return
        config = state["plans"][live["plan"]].get("music", {})
        if config.get("mode", "off") == "off":
            return
        if not self.run:
            self.run = Run(live["session"], config)
            self.stop = self.hass.bus.async_listen(EVENT_STATE_CHANGED, self.changed)
            self.watch_queue(self.run)
            if not previous:
                self.spawn(self.automatic(self.run, "start"))
            else:
                self.run.notice = "Reconnected. Check playback; automatic resume and stop are disarmed."
            self.publish()
        if previous and (activity_sound(previous) == "pause") != (activity_sound(live) == "pause"):
            self.spawn(self.automatic(self.run, "pause" if activity_sound(live) == "pause" else "resume"))
        if radio.output(state) and not self.claim and radio.ready(state, int(dt_util.now().timestamp())):
            self.claim = live["radio"]["queue"][0]["id"]
            self.spawn(self.speak(self.run, self.claim))

    async def automatic(self, run, op):
        async with self.lock:
            try:
                if self.host.closed or (self.run is not run and (op != "end" or self.host.state["live"])):
                    return
                async with asyncio.timeout(15):
                    route = Route(self.hass, run.config)
                    if op == "start":
                        await self.start(run, route)
                    elif op == "end":
                        if (run.owned and run.config["stop"] and route.client is run.client
                                and self.hass.states.is_state(route.target, "playing")
                                and route.queue().state == "playing" and route.identity() == run.owned):
                            await route.client.player_queues.stop(run.owned[0])
                    else:
                        await self.exclusive(run, route, op)
            except Unavailable as err:
                run.release()
                run.notice = str(err)
            except Exception:  # noqa: BLE001 - optional MA client errors must not affect hosting
                run.release()
                run.notice = UNCERTAIN
            finally:
                self.publish()

    async def start(self, run, route):
        config = run.config
        run.client = route.client
        original = self.hass.states.get(route.target)
        if not config["keep"]:
            initial = {e: getattr(route.client.players.get(route.ids[e]), "volume_level", None)
                       for e in route.members()}
            for entity, before in initial.items():
                preset = route.preset(entity)
                if "level" in preset and entity in route.members() and self.run is run:
                    try:
                        if route.level(entity) == before:
                            await route.volume(entity, preset["level"])
                    except Exception:  # noqa: BLE001 - isolate each MA player
                        run.notice = "Some preset levels were not confirmed. Check each room."
        if config["mode"] != "playlist" or self.run is not run:
            return
        if activity_sound(self.host.state["live"]) == "pause":
            run.notice = "Playlist start skipped during an exclusive activity."
            return
        current = self.hass.states.get(route.target)
        if (not current or current.state != original.state or any(
            current.attributes.get(k) != original.attributes.get(k)
            for k in ("active_queue", "media_content_id", "source")
        )):
            raise Unavailable(UNCERTAIN)
        try:
            before = route.identity()
        except Unavailable:
            before = None
        await self.hass.services.async_call(MA, "play_media", {
            "entity_id": route.target, "media_type": "playlist",
            "media_id": config["playlist"], "enqueue": "replace",
        }, blocking=True)

        def started():
            try:
                return route.queue().state == "playing" and route.identity() != before
            except Unavailable:
                return False

        await confirmed(started)
        run.owned = route.identity()
        run.next_item = item_id(route.queue().next_item)

    async def exclusive(self, run, route, op):
        pause = op == "pause"
        if (activity_sound(self.host.state["live"]) == "pause") != pause:
            return
        if pause:
            if self.hass.states.get(route.target).state != "playing":
                return
            q = route.queue()
            if q.state != "playing":
                return
            identity = route.identity()
            run.client = route.client
            run.held = (*identity, q.elapsed_time)
            run.expected = "paused"
            await route.client.player_queues.pause(q.queue_id)
            await confirmed(lambda: route.queue().state == "paused"
                            and self.hass.states.is_state(route.target, "paused"))
            if not run.held or route.identity() != identity:
                raise Unavailable(UNCERTAIN)
            run.held = (*identity, route.queue().elapsed_time)
        elif run.held:
            q = route.queue()
            if (route.client is not run.client or route.identity() != run.held[:2]
                    or q.state != "paused" or abs(q.elapsed_time - run.held[2]) > 1
                    or not self.hass.states.is_state(route.target, "paused")):
                raise Unavailable(UNCERTAIN)
            run.expected = "playing"
            await route.client.player_queues.play(q.queue_id)
            await confirmed(lambda: route.queue().state == "playing"
                            and self.hass.states.is_state(route.target, "playing"))
            run.held = None
        run.expected = None

    async def control(self, cmd):
        op = cmd.get("op")
        run = self.run
        if op == "check" and not self.host.state["live"]:
            config = music_settings(cmd.get("music"))
            if config["mode"] == "off" or cmd.get("revision") != self.host.state["revision"]:
                raise Conflict("Review the music settings first.")
        elif not run or cmd.get("session") != run.session:
            raise Conflict("That party has ended.")
        else:
            config = run.config

        def valid():
            return not self.host.closed and self.run is run and (
                run is not None or not self.host.state["live"]
                and cmd.get("revision") == self.host.state["revision"])

        if op == "level" and self.active:
            # Let a host override temporary gain without waiting for the end
            # of the clip. Restoration compares against our exact last write.
            try:
                route = Route(self.hass, config)
                if cmd.get("entity") not in route.members():
                    raise Unavailable("Choose a current room.")
                value = cmd.get("level")
                if type(value) is not int or not 0 <= value <= route.preset(cmd["entity"])["limit"]:
                    raise Unavailable("Choose a level within the room limit.")
                self.overrides.add(cmd["entity"])
                await route.volume(cmd["entity"], value)
                return {}
            except Exception:  # noqa: BLE001 - suppress private provider errors
                raise Unavailable("Check the room level and limit.") from None
            finally:
                self.publish()
        if self.lock.locked():
            raise Conflict("Sound is busy. Wait for this cue or room change to finish.")
        async with self.lock:
            try:
                route = Route(self.hass, config)
                entity = cmd.get("entity")
                async with asyncio.timeout(18):
                    if op == "share":
                        result = await route.share()
                        if valid():
                            return result
                        raise Unavailable("Party ended.")
                    if op == "check":
                        if not isinstance(entity, str) or entity not in route.members():
                            raise Unavailable("Choose one current room to check.")
                        if route.group and (not route.dynamic or route.ids[entity] in route.root.static_group_members):
                            raise Unavailable("Check this fixed member individually outside the group in Music Assistant.")
                        sound = await self.hass.async_add_executor_job(audio.chime)
                        if run:
                            run.notice = ""
                        await self.announce(route, sound, valid, entity)
                    elif op in ("pause", "resume"):
                        q = route.queue()
                        if q.state != ("playing" if op == "pause" else "paused"):
                            raise Unavailable("Playback changed. Check Now playing.")
                        run.release()
                        queues = route.client.player_queues
                        await (queues.pause if op == "pause" else queues.play)(q.queue_id)
                        await confirmed(lambda: route.queue().state ==
                                        ("paused" if op == "pause" else "playing"))
                    elif op == "level" and entity in route.members():
                        await route.volume(entity, cmd.get("level"))
                    elif op in ("join", "leave", "rejoin"):
                        await route.membership(entity, op, valid, cmd.get("level"))
                    else:
                        raise Unavailable("Choose a current room or playback control.")
                if run and op != "check":
                    run.notice = ""
                return {}
            except Unavailable:
                raise
            except Exception:  # noqa: BLE001 - never send backend exceptions or private URLs
                if op == "share":
                    raise Unavailable("Enable guest access in Music Assistant’s Party plugin.") from None
                raise Unavailable("Sound not confirmed. Check the room in Music Assistant.") from None
            finally:
                self.publish()

    async def announce(self, route, sound, valid, target=None):
        """Temporary independent gains. Restore only levels we still own."""
        if time.monotonic() < self.quiet_until:
            raise Unavailable("Waiting for an earlier announcement to clear.")
        members = route.members()
        if target is not None and target not in members:
            raise Unavailable("Choose a current room.")
        rooms = [target] if target else sorted(members)
        levels = {}
        for entity in rooms:
            try:
                player = route.player(entity)
            except Unavailable:
                continue
            if player.volume_muted:
                raise Unavailable("A room is muted. Check the group before announcing.")
            level = route.level(entity)
            preset = route.preset(entity)
            if level > preset["limit"]:
                raise Unavailable("Lower the room to its limit before announcing.")
            levels[entity] = (level, min(preset["limit"], round(level * (100 + preset["boost"]) / 100)))
        if not levels:
            raise Unavailable("No available rooms. Check sound in Music Assistant.")
        if not target and set(route.root.group_members) - {route.ids[e] for e in members}:
            raise Unavailable("Check unmapped group members in Music Assistant.")

        async def strategy(entity):
            try:
                return await route.client.config.get_player_config_value(
                    route.ids[entity], "announce_volume_strategy"
                ) == "none"
            except Exception:  # noqa: BLE001 - unknown strategy must fail closed
                return False

        strategies = set(levels)
        if not target and route.group and "play_announcement" in route.root.supported_features:
            strategies.add(route.target)
        async with asyncio.timeout(5):
            if not all(await asyncio.gather(*(strategy(e) for e in strategies))):
                raise Unavailable(STRATEGY)
        changed = {}
        self.overrides.clear()

        def allowed():
            try:
                if not valid():
                    return False
                if target and self.active:
                    # MA's targeted fallback can detach this one member while
                    # fetching the tone, then restore it. Never rebuild the group.
                    return route.player(target).active_group in (None, route.root.player_id)
                return members == route.members() and all(
                    e in levels or not route.client.players.get(route.ids[e]).available for e in rooms
                )
            except (Unavailable, KeyError, AttributeError):
                return False

        async def boost(entity, before, after):
            if not allowed() or route.level(entity) != before:
                raise Unavailable(UNCERTAIN)
            if before != after:
                changed[entity] = (before, after)
                await route.volume(entity, after)

        async def restore(entity, before, after):
            try:
                if entity not in self.overrides and route.level(entity) == after:
                    await route.volume(entity, before)
            except Exception:  # noqa: BLE001 - one lost room must not block other restores
                if self.run:
                    self.run.notice = "Check room levels. A previous level could not be confirmed."

        try:
            results = await asyncio.gather(*(boost(k, *v) for k, v in levels.items()),
                                           return_exceptions=True)
            if any(results) or not allowed() or any(
                route.level(k) != v[1] or route.player(k).volume_muted for k, v in levels.items()
            ):
                raise Unavailable(UNCERTAIN)
            self.active = audio.Fetch(self.hass, sound, allowed)
            try:
                await self.active.send(route.client, route.ids[target or route.target])
            except (Exception, asyncio.CancelledError):
                self.quiet_until = time.monotonic() + sound[2] + 3
                raise
        finally:
            self.active = None
            await asyncio.gather(*(restore(k, *v) for k, v in changed.items()))

    async def activity_clip(self, session, activity, clip, current=None):
        """Internal game adapter: a private clip, never MA queue media."""
        run = self.run

        def valid():
            live = self.host.state["live"]
            return (run and self.run is run and run.session == session and live
                    and live["current"] and activity_sound(live) == "pause"
                    and live["current"]["id"] == activity and (current is None or current()))

        async with self.lock:
            if not valid():
                raise Conflict("This round has ended.")
            route = Route(self.hass, run.config)
            if self.hass.states.get(route.target).state not in ("paused", "idle"):
                raise Unavailable("Pause the music before playing a clip.")
            sound = await self.hass.async_add_executor_job(audio.unpack, clip)
            await self.announce(route, sound, valid)

    async def speak(self, run, item):
        cmd = {"session": run.session, "item": item}

        def valid():
            live = self.host.state["live"]
            return (self.run is run and live and
                    (live["radio"]["speaking"] or {}).get("id") == item)

        try:
            async with self.lock:
                if self.run is not run:
                    return
                clip = await self.host.apply({**cmd, "op": "dj_claim"})
                if not clip or not valid():
                    return
                failed = True
                try:
                    sound = await self.hass.async_add_executor_job(audio.unpack, clip)
                    await self.announce(Route(self.hass, run.config), sound, valid)
                    failed = False
                except Unavailable as err:
                    run.notice = str(err)
                except Exception:  # noqa: BLE001 - decoder and provider errors may include private details
                    run.notice = "Room audio unconfirmed. Check the recording and speakers."
                finally:
                    if valid():
                        await self.host.apply({**cmd, "op": "dj_done", "failed": failed})
        except Conflict:
            pass
        except (ValueError, OSError, RuntimeError):
            run.notice = "Check the DJ and room output before continuing."
        finally:
            self.claim = None
            if self.run and not self.host.closed:
                self.publish()
                live = self.host.state["live"]
                if live and (queue := live.get("radio", {}).get("queue")) and queue[0]["id"] != item:
                    self.sync(live)
