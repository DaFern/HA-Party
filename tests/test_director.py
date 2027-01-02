"""Exercise the scheduling rules without a running Home Assistant instance."""

import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/ha_party"))
from director import DEFAULTS, Conflict, empty_state, next_wake, pace_hint, transition


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2028, 5, 3, 23, 50, tzinfo=UTC)
        self.state = empty_state()
        self.rows = [
            {"name": "Charades", "minutes": 15, "short": 7, "priority": "must"},
            {"name": "Snacks", "minutes": 10, "short": 5, "priority": "optional"},
        ]
        self.run_command("save", name="Friday", activities=self.rows, moments=[])
        self.key = next(iter(self.state["plans"]))
        self.game, self.food = [r["id"] for r in self.state["plans"][self.key]["activities"]]

    def run_command(self, op=None, **params):
        cmd = None if op is None else dict(op=op, revision=self.state["revision"], **params)
        self.state, events = transition(self.state, cmd, self.now)
        return [event["kind"] for event in events]

    def start_with(self, *times):
        moments = [{"name": f"Cue {i}", "time": t} for i, t in enumerate(times)]
        self.run_command("save", id=self.key, name="Friday", activities=[], moments=moments)
        return self.run_command("start", id=self.key)

    def test_reuse_and_handover(self):
        self.run_command("start", id=self.key)
        session = self.state["live"]["session"]
        self.run_command("priority", activity_id=self.game, value="skipped")
        self.run_command("play", activity_id=self.food)
        self.assertEqual(self.run_command("play", activity_id=self.game), ["activity_done", "activity_started"])
        self.assertEqual(self.state["live"]["status"], {self.game: "playing", self.food: "done"})
        self.assertEqual(self.run_command("skip"), ["activity_skipped"])
        self.assertEqual(self.run_command("end"), ["party_ended"])
        self.assertIsNone(next_wake(self.state))
        self.run_command("start", id=self.key)
        self.assertNotEqual(session, self.state["live"]["session"])
        self.assertEqual(self.state["live"]["status"], {self.game: "must", self.food: "optional"})

    def test_warning_overrun_and_extension(self):
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.game)
        self.run_command("pace")
        self.assertEqual(next_wake(self.state), self.now.timestamp() + 600)
        self.now += timedelta(minutes=10)
        self.assertEqual(self.run_command(), ["five_minutes"])
        self.assertEqual(self.run_command(), [])
        self.now += timedelta(minutes=7)
        self.assertEqual(self.run_command(), ["time_up"])
        self.assertTrue(self.state["live"]["current"]["over"])
        self.run_command("extend")
        self.assertEqual(self.state["live"]["current"]["due"], self.now.timestamp() + 600)
        self.now += timedelta(minutes=10)
        self.assertEqual(self.run_command(), ["time_up"])
        self.run_command("keep")
        self.assertIsNone(next_wake(self.state))
        self.assertEqual(self.run_command("finish"), ["activity_done"])
        self.run_command("play", activity_id=self.food)
        self.assertEqual(next_wake(self.state), self.now.timestamp() + 300)

    def test_recover_after_midnight_without_repeating(self):
        self.assertEqual(self.start_with("00:00", "23:50", "23:55", "00:00"),
                         ["party_started", "moment"])
        self.assertEqual(next_wake(self.state), self.now.timestamp() + 300)
        self.state = json.loads(json.dumps(self.state))
        self.now += timedelta(minutes=10, seconds=59)
        self.assertEqual(self.run_command(), ["moment", "moment"])
        self.assertEqual([m["status"] for m in self.state["live"]["moments"]],
                         ["fired", "missed", "fired", "fired"])
        self.state = json.loads(json.dumps(self.state))
        self.assertEqual(self.run_command(), [])
        self.assertIsNone(next_wake(self.state))

    def test_activity_recovery_skips_obsolete_warning(self):
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.game)
        self.state = json.loads(json.dumps(self.state))
        self.now += timedelta(hours=1)
        self.assertEqual(self.run_command(), ["time_up"])
        self.assertEqual(self.run_command(), [])
        self.assertEqual(self.state["live"]["current"]["name"], "Charades")

    def test_spring_gap(self):
        self.now = datetime(2028, 3, 26, 0, 45, tzinfo=ZoneInfo("Europe/London"))
        self.start_with("01:30")
        self.assertEqual(next_wake(self.state), datetime(2028, 3, 27, 0, 30, tzinfo=UTC).timestamp())

    def test_midnight_hold_reschedule_and_expiry(self):
        self.run_command("save", name="Friday", id=self.key, activities=[], moments=[
            {"name": "Finale", "trigger": "clock", "time": "00:00", "auto": True, "display": 10,
             "message": "Cheers", "remind": 5, "duration": 20}])
        self.run_command("start", id=self.key)
        live = self.state["live"]
        m = live["moments"][0]
        self.assertEqual(m["at"], self.now.timestamp() + 600)
        self.assertEqual(next_wake(self.state), m["at"] - 300)
        cmd = {"session": live["session"], "cue": m["id"]}
        self.now += timedelta(seconds=300)
        self.run_command()
        prompt = next(iter(self.state["live"]["prompts"]))
        self.assertEqual(next_wake(self.state), m["at"] - 10)
        self.now += timedelta(seconds=290)
        self.run_command()
        self.assertTrue(self.state["live"]["moments"][0]["showing"])
        self.run_command("answer", prompt=prompt, activity=None, choice="hold", **cmd)
        self.assertIsNone(next_wake(self.state))
        self.now += timedelta(seconds=12)
        self.assertEqual(self.run_command(), [])
        self.assertEqual(self.state["live"]["moments"][0]["status"], "held")
        self.run_command("cue", action="reschedule", time="00:02", **cmd)
        self.now += timedelta(seconds=108)
        self.assertEqual(self.run_command(), [])
        self.now += timedelta(seconds=10)
        self.assertEqual(self.run_command(), ["moment"])
        self.assertEqual(next_wake(self.state), self.now.timestamp() + 20)
        with self.assertRaises(ValueError):
            self.run_command("cue", action="go", **cmd)
        self.now += timedelta(seconds=20)
        self.assertEqual(self.run_command(), [])
        self.assertIsNone(next_wake(self.state))
        self.assertEqual(self.state["plans"][self.key]["moments"][0]["time"], "00:00")

    def test_activity_links_move_with_rows_and_skip_cancels(self):
        rows = self.state["plans"][self.key]["activities"]
        moments = [{"name": "Intro", "trigger": "start", "activity": self.game},
                   {"name": "Outro", "trigger": "finish", "activity": self.game, "auto": True}]
        self.run_command("save", name="Friday", id=self.key, activities=rows, moments=moments)
        self.run_command("start", id=self.key)
        session = self.state["live"]["session"]
        self.run_command("edit_tonight", session=session, activities=rows[::-1])
        self.run_command("save_as", session=session, name="Another")
        copy = next(p for p in self.state["plans"].values() if p["name"] == "Another")
        self.assertEqual(copy["activities"][1]["id"], copy["moments"][1]["activity"])
        self.assertNotEqual(copy["moments"][1]["activity"], self.game)
        self.run_command("play", activity_id=self.game)
        self.assertEqual(self.state["live"]["moments"][0]["status"], "ready")
        self.assertEqual(self.run_command("skip"), ["activity_skipped"])
        self.assertFalse(self.state["live"]["prompts"])
        self.assertEqual([m["status"] for m in self.state["live"]["moments"]], ["skipped"] * 2)
        self.run_command("end")
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.game)
        self.assertEqual(self.run_command("finish"), ["activity_done", "moment"])
        self.run_command("end")
        self.assertIsNone(next_wake(self.state))

    def test_repeated_hour(self):
        self.now = datetime(2028, 10, 29, 1, 45, tzinfo=ZoneInfo("Europe/London"), fold=0)
        self.start_with("01:30")
        self.assertEqual(next_wake(self.state), self.now.timestamp() + 45 * 60)

    def test_conflicting_hosts(self):
        self.run_command("start", id=self.key)
        stale = {"op": "play", "activity_id": self.food, "revision": self.state["revision"]}
        self.run_command("play", activity_id=self.game)
        with self.assertRaises(Conflict):
            transition(self.state, stale, self.now)
        for cmd in [
            {"op": "play", "activity_id": True}, {"op": "play", "activity_id": "unknown"},
            {"op": "play", "activity_id": self.game}, {"op": "delete", "id": self.key},
        ]:
            with self.assertRaises(ValueError):
                self.run_command(**cmd)
        self.assertEqual(self.state["live"]["status"], {self.game: "playing", self.food: "optional"})

    def test_plan_validation(self):
        plan = {"name": "Second", "activities": self.rows, "moments": []}
        for invalid in [
            {"name": "  "}, {"name": "friday"}, {"activities": self.rows * 2},
            {"moments": [{"name": "Toast", "time": "24:00"}]},
            {"activities": [{**self.rows[0], "short": 20}]},
            {"activities": [{**self.rows[0], "minutes": False}]},
            {"defaults": {**DEFAULTS, "gap": -1}},
            {"defaults": {**DEFAULTS, "gap": True}},
            {"defaults": {**DEFAULTS, "short": 30}},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.run_command("save", **{**plan, **invalid})
        self.run_command("save", **plan)
        self.run_command("delete", id=self.key)
        saved, = self.state["plans"].values()
        self.assertEqual(saved["name"], plan["name"])
        self.assertEqual(saved["defaults"], DEFAULTS)
        self.assertTrue({self.game, self.food}.isdisjoint(r["id"] for r in saved["activities"]))

    def test_tonight_is_independent_and_undo_keeps_clock(self):
        self.run_command("save", id=self.key, name="Friday",
                         activities=self.state["plans"][self.key]["activities"],
                         moments=[{"name": "Toast", "time": "23:51"}])
        original = self.state["plans"][self.key]
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.food)
        live = self.state["live"]
        session = live["session"]
        original_wake = next_wake(self.state)
        # Remove a row before the running timer, insert two new games.
        copy = {**self.rows[0], "name": "Second round"}
        self.run_command("edit_tonight", session=session,
                         activities=[live["activities"][1], self.rows[0], copy])
        self.assertEqual(self.state["live"]["current"], live["current"])
        self.assertEqual(next_wake(self.state), original_wake)
        self.assertEqual(len(self.state["live"]["status"]), 3)
        self.assertNotIn(self.game, self.state["live"]["status"])
        self.now += timedelta(minutes=1)
        self.assertEqual(self.run_command(), ["moment"])
        self.run_command("extend")
        self.run_command("undo_lineup", session=session)
        self.assertEqual(self.state["live"]["activities"], original["activities"])
        self.assertEqual(self.state["live"]["current"]["due"], live["current"]["due"] + 600)
        self.assertEqual(self.state["live"]["moments"][0]["status"], "fired")
        self.assertEqual(self.run_command(), [])
        self.assertEqual(self.state["plans"][self.key], original)

    def test_reorder_preserves_progress_and_copy_resets_it(self):
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.food)
        self.run_command("finish")
        self.run_command("play", activity_id=self.game)
        live = self.state["live"]
        session = live["session"]
        self.run_command("edit_tonight", session=session,
                         activities=list(reversed(live["activities"])))
        self.assertEqual(self.state["live"]["current"], live["current"])
        self.assertEqual(self.state["live"]["status"][self.food], "done")
        self.run_command("save_as", session=session, name="Picnic")
        self.run_command("skip")
        with self.assertRaises(ValueError):
            self.run_command("undo_lineup", session=session)
        self.run_command("end")
        key = next(k for k in self.state["plans"] if k != self.key)
        self.run_command("start", id=key)
        saved = self.state["live"]
        self.assertEqual([r["name"] for r in saved["activities"]], ["Snacks", "Charades"])
        self.assertEqual(set(saved["status"].values()), {"must", "optional"})
        self.assertTrue({self.food, self.game}.isdisjoint(saved["status"]))
        self.assertIsNone(saved["current"])
        self.assertNotIn("undo", saved)

    def test_tonight_refuses_stale_or_invalid_edits(self):
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.game)
        live = self.state["live"]
        game, food = live["activities"]
        for rows in [
            [food], [{**game, "minutes": 99}], [game, {**food, "id": "unknown"}],
            [game, {**food, "id": self.game}], [game, {**food, "short": 0}],
        ]:
            with self.assertRaises(ValueError):
                self.run_command("edit_tonight", session=live["session"], activities=rows)
        with self.assertRaises(Conflict):
            self.run_command("edit_tonight", session="expired", activities=[game])
        stale = {"op": "edit_tonight", "revision": self.state["revision"],
                 "session": live["session"], "activities": [game]}
        self.run_command("priority", activity_id=self.food, value="must")
        with self.assertRaises(Conflict):
            transition(self.state, stale, self.now)
        self.assertEqual(self.state["live"]["current"], live["current"])

    def test_upgrade_of_active_legacy_plan_is_idempotent(self):
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.food)
        live = self.state["live"]
        live.pop("activities")
        live["status"] = ["optional", "playing"]
        live["current"].pop("id")
        live["current"]["index"] = 1
        self.state["plans"][self.key] = {"name": "Friday", "moments": [], "activities": self.rows}
        wake = next_wake(self.state)
        self.assertEqual(self.run_command(), [])
        migrated = self.state
        key = migrated["live"]["current"]["id"]
        self.assertEqual(migrated["live"]["status"][key], "playing")
        self.assertEqual(migrated["plans"][self.key]["activities"][1]["id"], key)
        self.assertEqual(migrated["live"]["activities"][0]["priority"], "optional")
        self.assertEqual(migrated["plans"][self.key]["activities"][0]["priority"], "must")
        self.assertEqual(next_wake(migrated), wake)
        self.run_command()
        self.assertEqual(self.state, migrated)

    def guests(self):
        plan = self.state["plans"][self.key]
        self.run_command("save", id=self.key, **{**plan, "guests": [
            {"name": "Sam", "on_air": True, "note": "private", "pronunciation": "Sam",
             "group": "Friends", "source": "person.friend", "line": "Hello Sam"},
            {"name": "Jo", "group": "Friends", "on_air": True, "source": "person.other"},
            {"name": "Pat", "line": "Hidden", "group": "Friends"},
        ]})
        self.run_command("start", id=self.key)
        self.session = self.state["live"]["session"]
        return list(self.state["live"]["guests"])

    def attend(self, op, **kwargs):
        return self.run_command(op, session=self.session, **kwargs)

    def decision(self, choice):
        prompt, = self.state["live"]["prompts"].values()
        return {"op": "answer", "session": self.session, "activity": prompt["activity"],
                "prompt": prompt["id"], "choice": choice}

    def test_deferred_group_and_undo_are_private_and_once_only(self):
        sam, jo, pat = self.guests()
        self.run_command("play", activity_id=self.game)
        self.attend("check_in", ids=[sam, jo])
        stale = self.decision("now")
        self.attend("check_in", ids=[pat])
        with self.assertRaises(Conflict):
            transition(self.state, stale, self.now)
        self.state, events = transition(self.state, self.decision("later"), self.now)
        self.assertFalse(events)
        self.assertEqual(self.state["live"]["queued"], [sam, jo, pat])
        self.attend("leave", ids=[jo])
        self.attend("undo_guest")
        self.assertEqual(self.state["live"]["guests"][jo]["status"], "here")
        self.assertEqual(self.state["live"]["queued"], [sam, pat])
        self.state = json.loads(json.dumps(self.state))
        self.state, events = transition(
            self.state, {"op": "play", "activity_id": self.food, "revision": self.state["revision"]},
            self.now)
        self.assertEqual([e["kind"] for e in events], ["activity_done", "welcome", "activity_started"])
        self.assertEqual(events[1]["generic"], 1)
        self.assertEqual(events[1]["guests"], [{"name": "Sam", "pronunciation": "Sam", "line": "Hello Sam"}])
        self.assertNotIn("private", json.dumps(events))
        self.attend("leave", ids=[sam])
        self.attend("check_in", ids=[sam])
        self.assertFalse(self.state["live"]["prompts"])
        self.assertEqual(self.run_command("finish"), ["activity_done"])
        self.run_command("end")
        self.run_command("start", id=self.key)
        self.assertFalse(self.state["live"]["welcomed"])
        self.assertEqual(self.state["live"]["guests"][sam]["status"], "expected")
        with self.assertRaises(Conflict):
            transition(self.state, stale, self.now)

    def test_presence_is_only_a_grouped_hint(self):
        sam, jo, _ = self.guests()
        self.attend("suggest", source="person.friend")
        rev = self.state["revision"]
        self.attend("suggest", source="person.friend")
        self.assertEqual(self.state["revision"], rev)
        self.attend("suggest", source="person.other")
        self.assertEqual(next_wake(self.state), self.now.timestamp() + 10)
        self.now += timedelta(seconds=10)
        self.assertEqual(self.run_command(), [])
        prompt, = self.state["live"]["prompts"].values()
        self.assertTrue(prompt["ready"])
        self.assertEqual(prompt["ids"], [sam, jo])
        self.assertEqual(self.state["live"]["guests"][sam]["status"], "expected")
        self.state, _ = transition(self.state, self.decision("dismiss"), self.now)
        self.attend("suggest", source="person.friend")
        self.assertFalse(self.state["live"]["prompts"])
        self.now += timedelta(minutes=10)
        self.attend("suggest", source="person.friend")
        self.state, events = transition(self.state, self.decision("now"), self.now)
        self.assertEqual([e["kind"] for e in events], ["welcome"])
        self.attend("undo_guest")
        self.attend("check_in", ids=[sam])
        self.assertFalse(self.state["live"]["prompts"])

    def test_walk_in_quiet_cancel_and_empty_plan(self):
        self.run_command("start", id=self.key)
        self.session = self.state["live"]["session"]
        self.attend("walk_in", name="Friend")
        self.attend("undo_guest")
        self.assertFalse(self.state["live"]["guests"])
        self.attend("walk_in", name="Friend")
        self.state, events = transition(self.state, self.decision("quiet"), self.now)
        self.assertEqual(events, [])
        self.run_command("play", activity_id=self.game)
        self.attend("walk_in", name="Another")
        self.state, _ = transition(self.state, self.decision("later"), self.now)
        self.attend("cancel_welcome", ids=self.state["live"]["queued"])
        self.assertEqual(self.run_command("finish"), ["activity_done"])
        self.assertFalse(self.state["plans"][self.key]["guests"])

    def test_decisions_expire_and_are_bound_to_activity_and_session(self):
        self.guests()
        self.run_command("play", activity_id=self.game)
        self.now += timedelta(minutes=10)
        self.run_command()
        answer = self.decision("extend")
        for invalid in [{"session": "different"}, {"activity": self.food},
                        {"prompt": "missing"}, {"choice": "now"}]:
            with self.assertRaises(Conflict):
                transition(self.state, {**answer, **invalid}, self.now)
        self.now += timedelta(minutes=5)
        with self.assertRaises(Conflict):
            transition(self.state, answer, self.now)
        self.run_command()
        self.state = json.loads(json.dumps(self.state))
        answer = self.decision("keep")
        self.run_command("pace")
        self.state, _ = transition(self.state, answer, self.now)
        self.assertIsNone(next_wake(self.state))
        with self.assertRaises(Conflict):
            transition(self.state, answer, self.now)
        self.run_command("extend")
        self.now += timedelta(minutes=10)
        self.run_command()
        answer = self.decision("finish")
        self.now += timedelta(minutes=11)
        self.assertEqual(self.run_command(), [])
        self.assertTrue(self.state["live"]["current"]["over"])
        with self.assertRaises(Conflict):
            transition(self.state, answer, self.now)

    def test_guest_input_and_pacing(self):
        plan = self.state["plans"][self.key]
        for invalid in [{"on_air": 1}, {"source": "light.room"}, {"note": "x" * 501}]:
            with self.assertRaises(ValueError):
                self.run_command("save", id=self.key, **{**plan, "guests": [{"name": "Guest", **invalid}]})
        self.run_command("save", id=self.key, **{**plan, "moments": [{"name": "Cake", "time": "00:14"}]})
        self.run_command("start", id=self.key)
        self.run_command("play", activity_id=self.food)
        self.assertIn("Short pace", pace_hint(self.state, self.now.timestamp()))
        self.run_command("pace")
        self.assertFalse(pace_hint(self.state, self.now.timestamp()))
