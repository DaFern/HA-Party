"""Local room mappings, steady looks and compare-before-restore device leases."""

import asyncio
import secrets
from copy import deepcopy
from datetime import datetime
from re import fullmatch

from aiohttp import web
from homeassistant.components.homeassistant.scene import DATA_PLATFORM
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import programmes
from .const import DOMAIN
from .director import Conflict, _next_time, _plan, transition
from .programmes import number, text


def mapping(data):
    if not isinstance(data, dict) or not data:
        raise ValueError("Check room settings.")
    devices, looks = {}, {}
    for key, dest in (("devices", devices), ("looks", looks)):
        rows = data.get(key)
        if not isinstance(rows, dict) or len(rows) > 64:
            raise ValueError("Use up to 64 devices and 64 looks.")
        for name, row in rows.items():
            if not isinstance(row, dict) or len(row) > 64:
                raise ValueError("Check each room and look.")
            if key == "devices":
                if not fullmatch(r"(light|media_player)\.[a-z0-9_]{1,220}", name):
                    raise ValueError("Choose a light, TV or receiver.")
                device = dest[name] = {"room": text(row.get("room", "")), "name": text(row.get("name", ""))}
                if name.startswith("light."):
                    device.update(limit=number(row.get("limit", 255), 1, 255),
                                  fixed=row.get("fixed") is True)
                continue
            if not text(name) or name != name.strip() or name in ("__proto__", "constructor", "prototype"):
                raise ValueError("Give each look a distinct name.")
            look = dest[name] = {}
            for entity, value in row.items():
                if entity not in devices or not isinstance(value, dict):
                    raise ValueError("Choose a mapped device for this look.")
                if entity.startswith("light."):
                    level = number(value.get("brightness"), 1, 255)
                    if set(value) - {"brightness", "color_temp_kelvin"}:
                        raise ValueError("Only steady brightness and white temperature are supported.")
                    look[entity] = {"brightness": level}
                    if kelvin := value.get("color_temp_kelvin"):
                        look[entity]["color_temp_kelvin"] = number(kelvin, 1000, 10000)
                elif source := text(value.get("source", ""), 160):
                    look[entity] = {"source": source}
                else:
                    raise ValueError("Choose an input or leave the device alone.")
    return {"devices": devices, "looks": looks}


def scene(hass, key, devices):
    """Extract only inspectable steady light settings. Never activate an opaque scene."""
    platform = hass.data.get(DATA_PLATFORM)
    entity = platform and isinstance(key, str) and platform.entities.get(key)
    config = getattr(entity, "scene_config", None)
    if not config or not config.states:
        raise ValueError("Use a local Home Assistant scene with inspectable lights.")
    result = {}
    for target, state in config.states.items():
        attrs = state.attributes
        if (not target.startswith("light.") or target not in devices or state.state != "on"
                or not attrs.get("brightness") or attrs.get("flash")
                or attrs.get("effect") not in (None, "off", "None")
                or attrs.get("color_mode") not in (None, "brightness", "color_temp", "white")):
            raise ValueError("Use only mapped, steady, dimmable white lights set to on.")
        result[target] = {"brightness": attrs["brightness"]}
        if attrs.get("color_temp_kelvin"):
            result[target]["color_temp_kelvin"] = attrs["color_temp_kelvin"]
    return result


def layer(row):
    return (row["look"], row.get("omit_lights", False), row.get("omit_inputs", False))


def layers(state):
    live = state["live"]
    if not live:
        return []
    plan = state["plans"][live["plan"]]
    active = live["current"] or {}
    rows = [plan, *(a for a in live["activities"] if a["id"] == active.get("id")),
            *(m for m in live["moments"] if m["status"] == "running")]
    stack = [layer(row) for row in rows if row.get("look")]
    routing = next((m for m in live["moments"] if m.get("routing")), None)
    if routing:
        stack.append((routing["look"], True, False))
    return stack


def targets(config, stack):
    result = {}
    for look, omit_lights, omit_inputs in stack:
        for entity, fields in config["looks"][look].items():
            omitted = omit_lights if entity.startswith("light.") else omit_inputs
            if omitted:
                continue
            device = config["devices"][entity]
            fields = fields.copy()
            if "brightness" in fields:
                fields["brightness"] = (device["limit"] if device["fixed"]
                                        else min(fields["brightness"], device["limit"]))
            result[entity] = fields
    return result


def inspect_device(hass, entity, fields):
    state = hass.states.get(entity)
    if not state or state.state in ("unknown", "unavailable"):
        raise ValueError("Offline")
    attrs = state.attributes
    if "source" in fields:
        sources = attrs.get("source_list") or []
        if (state.state in ("off", "standby") or attrs.get("mass_player_type")
                or not attrs.get("source") or attrs["source"] not in sources or fields["source"] not in sources):
            raise ValueError("Turn on and check available inputs")
        return {"source": attrs["source"]}
    modes = attrs.get("supported_color_modes") or []
    if (attrs.get("entity_id") or attrs.get("group_entities") or not set(modes) - {"onoff", "unknown"}
            or attrs.get("effect") not in (None, "off", "None") or state.state not in ("on", "off")):
        raise ValueError("Use a single, steady dimmable light")
    if "color_temp_kelvin" in fields and (
        "color_temp" not in modes or not (attrs.get("min_color_temp_kelvin") or 0)
        <= fields["color_temp_kelvin"] <= (attrs.get("max_color_temp_kelvin") or 10000)
    ):
        raise ValueError("Check white temperature range")
    if state.state == "off":
        return {"off": True}
    if not attrs.get("brightness"):
        raise ValueError("Cannot verify brightness")
    result = {"brightness": attrs["brightness"]}
    if attrs.get("color_mode") == "color_temp" and attrs.get("color_temp_kelvin"):
        result["color_temp_kelvin"] = attrs["color_temp_kelvin"]
    elif "color_temp_kelvin" in fields:
        raise ValueError("Cannot safely restore the original colour")
    return result


def schedule(moments, now, *, live=False):
    warnings, times, timeline, stamps = [], [], [], {}
    for m in moments:
        if not m["time"] or (live and m["status"] not in ("pending", "running")):
            continue
        at = m["at"] if live else _next_time(now, m["time"])
        if "id" in m:
            stamps[m["id"]] = at
        date = datetime.fromtimestamp(at, now.tzinfo)
        start = at - programmes.lead(m)
        if date.date() != now.date():
            warnings.append(f"{m['name']}: today’s time passed or unavailable; check the date.")
        if start <= now.timestamp():
            warnings.append(f"{m['name']}: start or lead-in already reached.")
        times.append((start, at + (m.get("duration", 1) or 86400), m["name"]))
        timeline.append((at, f"{date:%a %d %b %Y %H:%M %Z} · {m['name']}"))
    for i, (start, end, name) in enumerate(times):
        for other, finish, title in times[:i]:
            if other < end and finish > start:
                warnings.append(f"Overlap: {name} / {title}")
                break
    return {"timeline": [label for _, label in sorted(timeline)], "warnings": warnings, "schedule": stamps}


def reschedule_preview(state, cmd, now):
    candidate, _ = transition(state, {**cmd, "op": "cue", "action": "reschedule"}, now)
    check = schedule(candidate["live"]["moments"], now, live=True)
    return {"at": check["schedule"][cmd["cue"]], "warnings": check["warnings"]}


def preflight(host, plan, now):
    config = host.state.get("rooms", {})
    result = schedule(plan["moments"], now)
    warnings = result["warnings"]
    rows = [plan, *plan["activities"], *plan["moments"]]
    for entry in dict.fromkeys(layer(row) for row in rows if row.get("look")):
        for entity, fields in targets(config, [entry]).items():
            device = config["devices"][entity]
            try:
                inspect_device(host.hass, entity, fields)
            except ValueError as err:
                warnings.append(f"{entry[0]} · {device['name'] or entity}: {err}")
    return result


class Rooms:
    """Coalesce changes per device. Never replay a completed step on retry."""

    def __init__(self, host, publish):
        self.host, self.hass, self.publish = host, host.hass, publish
        self.stack = []
        self.owned = {}
        self.released = set()
        self.failures = {}
        self.jobs = {}
        self.desired = {}
        self.test = self.cancel = self.key = None
        self.stopped = bool(host.state["live"])
        self.unsubscribe = self.hass.bus.async_listen(EVENT_STATE_CHANGED, self.changed)

    @callback
    def changed(self, event):
        entity = event.data["entity_id"]
        if self.host.closed or entity in self.jobs or entity not in self.owned:
            return
        _, last = self.owned[entity]
        try:
            current = inspect_device(self.hass, entity, last)
        except ValueError as err:
            self.failures[entity] = str(err)
        else:
            if current == last:
                return
            self.release(entity)
        self.publish()

    def release(self, entity):
        self.owned.pop(entity, None)
        self.released.add(entity)
        self.failures.pop(entity, None)

    def view(self):
        return {"failures": dict(self.failures), "manual": sorted(self.released),
                "testing": bool(self.test), "busy": bool(self.jobs), "stopped": self.stopped}

    def sync(self, previous):
        live = self.host.state["live"]
        if bool(live) != bool(previous):
            self.key = None
        if live and not previous:
            self.stopped = False
            self.released.clear()
            self.failures.clear()
        stack = layers(self.host.state) if not self.stopped else []
        if self.stack != stack and not self.test:
            self.set_stack(stack)

    def set_stack(self, stack):
        self.stack = stack
        config = self.host.state.get("rooms", {})
        desired = targets(config, stack)
        old, self.desired = self.desired, desired
        for entity in set(old) | set(desired) | set(self.owned):
            if old.get(entity) != desired.get(entity):
                self.failures.pop(entity, None)
                self.schedule(entity)

    def schedule(self, entity):
        if entity not in self.jobs and entity not in self.released:
            # A no-op or offline check can finish synchronously. Register before running.
            self.jobs[entity] = self.hass.async_create_task(self.run(entity), eager_start=False)

    async def run(self, entity):
        try:
            while not self.host.closed:
                wanted = self.desired.get(entity)
                try:
                    await self.change(entity, wanted)
                    self.failures.pop(entity, None)
                except ValueError as err:
                    self.failures[entity] = str(err)
                except Exception:  # noqa: BLE001 - isolate individual provider errors
                    self.failures[entity] = "Could not confirm; check the device"
                if wanted == self.desired.get(entity) or entity in self.released:
                    break
        finally:
            self.jobs.pop(entity, None)
            self.publish()

    async def change(self, entity, wanted):
        lease = self.owned.get(entity)
        if not lease and not wanted:
            return
        original, last = lease or (None, None)
        current = inspect_device(self.hass, entity, wanted or last)
        if lease and current != last:
            self.release(entity)
            return
        before = original or current
        fields = (wanted or before).copy()
        if wanted and "brightness" in wanted and "color_temp_kelvin" in before:
            fields.setdefault("color_temp_kelvin", before["color_temp_kelvin"])
        if "brightness" in fields:
            device = self.host.state["rooms"]["devices"][entity]
            fields["brightness"] = (device["limit"] if device["fixed"]
                                    else min(fields["brightness"], device["limit"]))
        if current == fields:
            if not wanted:
                self.owned.pop(entity, None)
            return
        if "source" in fields:
            inspect_device(self.hass, entity, fields)
        domain, action = ("media_player", "select_source") if "source" in fields else (
            "light", "turn_off" if fields.get("off") else "turn_on")
        # Core merges the service target into its data argument in place.
        data = {} if fields.get("off") else fields.copy()
        async with asyncio.timeout(8):
            await self.hass.services.async_call(domain, action, data, target={"entity_id": entity},
                                                blocking=True)
            # Integrations can return before the state push. Never retry a write here.
            for _ in range(16):
                observed = inspect_device(self.hass, entity, wanted or last)
                if all(observed.get(k) == v for k, v in fields.items()):
                    break
                if observed != current:
                    raise ValueError("Device changed; check manually")
                await asyncio.sleep(0.1)
            else:
                raise ValueError("No confirmation; check manually")
        if wanted:
            self.owned[entity] = (before, observed)
        else:
            self.owned.pop(entity, None)

    @callback
    def finish_test(self, *_):
        if self.cancel:
            self.cancel()
        self.test = self.cancel = self.key = None
        self.set_stack([])
        self.publish()

    def control(self, cmd):
        state = self.host.state
        live, op = state["live"], cmd.get("op")
        if self.host.closed or state["revision"] != cmd.get("revision"):
            raise Conflict("Review the latest party settings.")
        if op == "scene":
            return scene(self.hass, cmd.get("scene"), state.get("rooms", {}).get("devices", {}))
        if op == "release" and isinstance(entity := cmd.get("entity"), str) and entity in self.failures:
            if entity in self.jobs:
                raise Conflict("Wait for device confirmation.")
            self.release(entity)
            self.publish()
            return {}
        if op == "check":
            key = cmd.get("plan")
            if not isinstance(key, str) or key not in state["plans"]:
                raise ValueError("Choose a saved party.")
            return preflight(self.host, state["plans"][key], dt_util.now())
        if op == "preview" and isinstance(draft := cmd.get("draft"), dict):
            key = draft.get("id")
            previous = state["plans"].get(key, {}) if isinstance(key, str) else {}
            plan = _plan(draft, previous.get("activities", []))
            programmes.validate(plan, state.get("rooms", {}))
            return preflight(self.host, plan, dt_util.now())
        if op == "test_screen" and not live and not self.test:
            self.key = secrets.token_urlsafe(32)
            return {"key": self.key}
        if op == "screen" and (live or self.test):
            self.key = self.key or secrets.token_urlsafe(32)
            return {"key": self.key}
        if op == "stop_test" and self.test:
            self.finish_test()
        elif op == "test" and not live and not self.test and not self.jobs and not self.owned:
            name = text(cmd.get("look", ""))
            if name and name not in state.get("rooms", {}).get("looks", {}):
                raise ValueError("Choose a saved look.")
            stack = [(name, False, False)] if name else []
            devices = sorted(targets(state.get("rooms", {}), stack))
            if cmd.get("confirm") != devices:
                return {"devices": devices}
            self.test = int(dt_util.now().timestamp()) + 10
            self.released.clear()
            self.failures.clear()
            self.set_stack(stack)
            self.cancel = async_call_later(self.hass, 15, self.finish_test)
        elif op == "restore" and live and cmd.get("session") == live["session"]:
            self.stopped = True
            self.set_stack([])
        elif op == "resume" and live and cmd.get("session") == live["session"] and self.stopped:
            self.stopped = False
            self.set_stack(layers(state))
        elif op == "retry" and isinstance(entity := cmd.get("entity"), str) and entity in self.failures:
            self.schedule(entity)
        else:
            raise ValueError("Check the selected devices or wait for restoration.")
        self.publish()
        return {}

    async def close(self):
        self.unsubscribe()
        self.key = None
        await asyncio.gather(*self.jobs.values(), return_exceptions=True)


class ScreenView(HomeAssistantView):
    """No HA login on the guest browser. Ephemeral, read-only, session-scoped link."""

    name = "api:ha_party:screen"
    url = "/api/ha_party/screen"
    requires_auth = False

    async def get(self, request):
        return web.Response(content_type="text/html", headers={"Cache-Control": "no-store",
                            "Referrer-Policy": "no-referrer"}, text="""<!doctype html>
<meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>HA Party</title><style>body{margin:0;display:grid;min-height:100vh;place-items:center;
background:#101829;color:#f3f6ff;font:600 6vmin system-ui;text-align:center}
main{width:90vw;overflow-wrap:anywhere}</style><main>HA Party</main>
<script>
const key=location.hash.slice(1), screenText=document.querySelector("main");
history.replaceState(null,"",location.pathname);
async function refresh(){
  try {
    const r=await fetch(location.pathname,{method:"POST",credentials:"omit",
      headers:{"X-Party-Screen":key},cache:"no-store",signal:AbortSignal.timeout(3000)});
    if(r.status===404){screenText.textContent="HA Party";return;}
    const data=await r.json();
    screenText.textContent=data.until ? Math.max(0,data.until-data.now) : data.text || "HA Party";
  } catch {screenText.textContent="HA Party";}
  setTimeout(refresh,500);
}
if(key) refresh();
</script>""")

    async def post(self, request):
        host = request.app[KEY_HASS].data.get(DOMAIN)
        key = request.headers.get("X-Party-Screen", "")
        if (not host or host.closed or not host.rooms.key or not key.isascii()
                or not secrets.compare_digest(key, host.rooms.key)):
            raise web.HTTPNotFound
        now = int(dt_util.now().timestamp())
        test = host.rooms.test
        data = ({"until": test, "now": now} if test > now else {"text": "Rehearsal complete"}) if test else (
            programmes.screen(host.state, now))
        return web.json_response(data, headers={"Cache-Control": "no-store"})


async def save(host, cmd):
    if host.state["live"] or host.rooms.test or host.rooms.jobs or host.rooms.owned:
        raise Conflict("Finish the party and room restoration first.")
    if cmd.get("revision") != host.state["revision"]:
        raise Conflict("Rooms changed. Check the latest settings.")
    config = mapping(cmd.get("rooms"))
    candidate = deepcopy(host.state)
    for plan in candidate["plans"].values():
        programmes.validate(plan, config)
    candidate["rooms"] = config
    candidate["revision"] += 1
    await host.commit(candidate, [])
