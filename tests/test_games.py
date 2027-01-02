"""Exercise standalone game progression, live edits, scoring and restarts."""

import json
import sys
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/ha_party"))
import games
from director import Conflict, empty_state, next_wake, transition

PACK = "1" * 32
QUIZ = {"kind": "quiz", "bank": PACK, "scoring": "team", "rounds": 2,
        "questions": 2, "seconds": 20, "writing": 8}
ROW = {"name": "Challenge", "minutes": 15, "short": 6, "priority": "optional"}


class GameTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2028, 1, 1, 19, tzinfo=UTC)
        self.state = empty_state()
        self.state["banks"] = {PACK: {"kind": "quiz", "name": "Box", "items": [
            {"question": f"Prompt {i}", "answer": f"Secret {i}"} for i in range(1, 6)
        ]}}

    def send(self, op, **data):
        self.state, events = transition(self.state, dict(op=op, revision=self.state["revision"], **data), self.now)
        return events

    def start(self, config=QUIZ, pace="normal"):
        self.send("save", name="Example", activities=[dict(ROW, game=config), dict(ROW, name="Food")],
                  moments=[{"name": "Toast", "time": "19:03"}])
        self.plan = next(iter(self.state["plans"]))
        self.original = deepcopy(self.state["plans"][self.plan])
        self.send("start", id=self.plan, pace=pace)
        self.session = self.live["session"]
        self.game, self.food = [r["id"] for r in self.live["activities"]]
        self.send("play", activity_id=self.game)

    def play(self, action, **data):
        return self.send("game", session=self.session, activity=self.game, action=action, **data)

    @property
    def live(self):
        return self.state["live"]

    @property
    def view(self):
        return games.view(self.state)

    def test_short_round_writing_pause_repeat_and_deadlines(self):
        self.start(pace="short")
        self.assertEqual(self.view["rounds"], 1)
        self.assertNotIn("prompt", self.view)
        self.play("next")
        self.assertEqual(self.view["prompt"], "Prompt 1")
        self.now += timedelta(seconds=23)
        self.play("pause")
        self.assertEqual(self.view["left"], -3)
        self.now += timedelta(seconds=90)
        self.state = json.loads(json.dumps(self.state))
        self.play("resume")
        self.assertEqual(self.view["due"] + 8, self.now.timestamp() + 5)
        self.play("repeat")
        self.assertEqual(self.view["due"], self.now.timestamp() + 20)
        self.now += timedelta(seconds=68)
        self.state, events = transition(self.state, None, self.now)
        self.assertIn("moment", [e["kind"] for e in events])
        self.assertNotIn("Secret", str(self.view) + str(events))
        self.assertEqual(self.play("reveal"), [])
        self.assertEqual(self.view["answer"], "Secret 1")
        self.play("next")
        self.assertTrue(self.view["last"])
        self.play("skip")
        self.assertEqual(self.view["phase"], "final")
        self.assertNotIn("answer", self.view)

    def test_rain_swap_preserves_scores_and_current_question(self):
        self.start()
        self.play("add", name="Blue")
        self.play("next")
        self.play("reveal")
        self.play("award", name="Blue", part="correct")
        self.play("next")
        before = deepcopy(self.live["current"])
        wake = next_wake(self.state)
        first = self.live["activities"][0]
        rows = [dict(ROW, name="Indoor", minutes=18), first,
                dict(ROW, name="Later", game=dict(QUIZ, rounds=1))]
        self.send("edit_tonight", session=self.session, activities=rows)
        self.assertEqual(self.live["current"], before)
        self.assertEqual(next_wake(self.state), wake)
        self.assertEqual(self.view["scores"], {"Blue": 1})
        self.assertEqual(self.view["prompt"], "Prompt 2")
        self.send("save_as", session=self.session, name="Wet weather")
        self.assertNotIn("scores", str(self.state["plans"]))
        self.send("undo_lineup", session=self.session)
        self.assertEqual(self.live["current"], before)
        self.play("skip")
        self.assertEqual(self.view["round"], 2)
        self.assertEqual(self.view["number"], 1)
        self.assertEqual(self.state["plans"][self.plan], self.original)

    def test_tie_repeated_award_guard_undo_and_restart(self):
        self.start(dict(QUIZ, questions=1, rounds=1))
        self.play("add", name="Late")
        self.play("next")
        with self.assertRaises(ValueError):
            self.play("award", name="Late", part="correct")
        self.play("reveal")
        rev = self.state["revision"]
        self.play("award", name="Late", part="correct")
        self.state = json.loads(json.dumps(self.state))
        with self.assertRaises(Conflict):
            transition(self.state, {"op": "game", "session": self.session, "activity": self.game,
                                    "revision": rev, "action": "award", "name": "Late",
                                    "part": "correct"}, self.now)
        with self.assertRaises(ValueError):
            self.play("award", name="Late", part="correct")
        with self.assertRaises(ValueError):
            self.play("reveal")
        self.play("add", name="Early")
        self.play("add", name="Other")
        self.play("award", name="Other", part="correct")
        self.play("undo")
        self.play("award", name="Early", part="correct")
        self.play("next")
        self.assertEqual(self.view["winners"], ["Late", "Early"])
        self.play("undo")
        self.assertEqual(self.view["winners"], ["Late"])
        self.play("award", name="Early", part="correct")
        self.play("tie")
        self.assertEqual(self.view["prompt"], "Prompt 2")
        self.play("reveal")
        with self.assertRaises(ValueError):
            self.play("award", name="Other", part="correct")
        self.play("award", name="Early", part="correct")
        self.play("next")
        self.send("finish")
        self.assertEqual(self.live["results"][self.game]["winners"], ["Early"])
        self.send("play", activity_id=self.game)
        self.play("next")
        self.assertEqual(self.view["prompt"], "Prompt 3")
        self.assertFalse(self.view["scores"])
        self.send("end")
        self.send("start", id=self.plan)
        self.assertNotIn("results", self.live)
        self.assertNotIn("used", self.live)

    def test_board_and_unscored_timer(self):
        self.start({"kind": "board", "scoring": "individual"})
        for name in ("A", "B"):
            self.play("add", name=name)
            self.play("award", name=name, part="point")
        self.play("tie")
        self.play("award", name="B", part="point")
        self.play("undo")
        self.send("play", activity_id=self.food)
        self.assertIsNone(self.view)
        self.assertEqual(self.live["results"][self.game]["winners"], ["A", "B"])
        self.send("finish")
        self.assertEqual(self.state["plans"][self.plan], self.original)

    def test_no_reveals_on_skip_and_manual_tiebreak_when_exhausted(self):
        self.start(dict(QUIZ, questions=5, rounds=1))
        for name in ("One", "Two"):
            self.play("add", name=name)
        self.play("next")
        for _ in range(5):
            self.play("skip")
        self.assertFalse(self.view["points"])
        self.play("tie")
        self.assertEqual(self.view["phase"], "board")
        self.assertNotIn("answer", self.view)
        self.play("award", name="Two", part="point")
        self.assertEqual(self.view["winners"], ["Two"])

    def test_unscored_quiz_and_session_guards(self):
        self.start(dict(QUIZ, scoring="none"))
        with self.assertRaises(ValueError):
            self.play("add", name="Team")
        with self.assertRaises(ValueError):
            self.send("game", session="expired", activity=self.game, action="next")
        self.play("next")
        self.play("reveal")
        self.assertFalse(self.view["points"])
        self.send("finish")
        self.assertFalse(self.live.get("results"))

    def test_invalid_and_spoofed_settings(self):
        for bad in ({"kind": "music"}, {"rounds": 3}, {"short": 3}, {"seconds": True},
                    {"writing": -1}, {"bank": "a"*32}, {"questions": 0}, {"scoring": "other"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.start({**QUIZ, **bad})
        self.start(dict(QUIZ, answer="Rejected", scores={"Blue": 999}, index=1))
        self.assertNotIn("Rejected", str(self.original))
        self.assertFalse(self.view["scores"])
