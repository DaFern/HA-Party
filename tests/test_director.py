"""Exercise the scheduling rules without a running Home Assistant instance."""

import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/ha_party"))
from director import Conflict, empty_state, next_wake, transition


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
        self.run_command("priority", index=0, value="skipped")
        self.run_command("play", index=1)
        self.assertEqual(self.run_command("play", index=0), ["activity_done", "activity_started"])
        self.assertEqual(self.state["live"]["status"], ["playing", "done"])
        self.assertEqual(self.run_command("skip"), ["activity_skipped"])
        self.assertEqual(self.run_command("end"), ["party_ended"])
        self.assertIsNone(next_wake(self.state))
        self.run_command("start", id=self.key)
        self.assertNotEqual(session, self.state["live"]["session"])
        self.assertEqual(self.state["live"]["status"], ["must", "optional"])

    def test_warning_overrun_and_extension(self):
        self.run_command("start", id=self.key)
        self.run_command("play", index=0)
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
        self.run_command("play", index=1)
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
        self.run_command("play", index=0)
        self.state = json.loads(json.dumps(self.state))
        self.now += timedelta(hours=1)
        self.assertEqual(self.run_command(), ["time_up"])
        self.assertEqual(self.run_command(), [])
        self.assertEqual(self.state["live"]["current"]["name"], "Charades")

    def test_spring_gap(self):
        self.now = datetime(2028, 3, 26, 0, 45, tzinfo=ZoneInfo("Europe/London"))
        self.start_with("01:30")
        self.assertEqual(next_wake(self.state), datetime(2028, 3, 27, 0, 30, tzinfo=UTC).timestamp())

    def test_repeated_hour(self):
        self.now = datetime(2028, 10, 29, 1, 45, tzinfo=ZoneInfo("Europe/London"), fold=0)
        self.start_with("01:30")
        self.assertEqual(next_wake(self.state), self.now.timestamp() + 45 * 60)

    def test_conflicting_hosts(self):
        self.run_command("start", id=self.key)
        stale = {"op": "play", "index": 1, "revision": self.state["revision"]}
        self.run_command("play", index=0)
        with self.assertRaises(Conflict):
            transition(self.state, stale, self.now)
        for cmd in [
            {"op": "play", "index": True}, {"op": "play", "index": -1},
            {"op": "play", "index": 0}, {"op": "delete", "id": self.key},
        ]:
            with self.assertRaises(ValueError):
                self.run_command(**cmd)
        self.assertEqual(self.state["live"]["status"], ["playing", "optional"])

    def test_plan_validation(self):
        plan = {"name": "Second", "activities": self.rows, "moments": []}
        for invalid in [
            {"name": "  "}, {"name": "friday"}, {"activities": self.rows * 2},
            {"moments": [{"name": "Toast", "time": "24:00"}]},
            {"activities": [{**self.rows[0], "short": 20}]},
            {"activities": [{**self.rows[0], "minutes": False}]},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.run_command("save", **{**plan, **invalid})
        self.run_command("save", **plan)
        self.run_command("delete", id=self.key)
        self.assertEqual(list(self.state["plans"].values()), [plan])
