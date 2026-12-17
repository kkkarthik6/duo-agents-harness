import unittest

from engine import track_rubric as rubric

SIMPLE_GAME = dict(screens=0, features=1, footprint=0, choices=1, external=0, checkability=1)
BIG_GAME = dict(screens=2, features=2, footprint=2, choices=1, external=2, checkability=1)
TODO_CHANGE = dict(screens=0, features=1, footprint=0, choices=0, external=0, checkability=0)
MID_APP = dict(screens=1, features=1, footprint=1, choices=1, external=0, checkability=0)


class RubricTests(unittest.TestCase):
    def test_the_total_picks_the_track(self):
        self.assertEqual(rubric.decide(SIMPLE_GAME)[0], "fast")
        self.assertEqual(rubric.decide(TODO_CHANGE)[0], "fast")
        self.assertEqual(rubric.decide(MID_APP)[0], "medium")
        self.assertEqual(rubric.decide(BIG_GAME)[0], "full")

    def test_the_reason_shows_the_scorecard(self):
        reason = rubric.decide(SIMPLE_GAME)[1]
        self.assertIn("Score 3 of 12", reason)
        self.assertIn("features 1", reason)

    def test_thresholds_can_be_tuned(self):
        self.assertEqual(rubric.decide(SIMPLE_GAME, fast_max=2)[0], "medium")
        self.assertEqual(rubric.decide(BIG_GAME, medium_max=10)[0], "medium")

    def test_overrides(self):
        self.assertEqual(rubric.decide(BIG_GAME, override="fast"), ("fast", "You chose the fast track"))
        self.assertEqual(rubric.decide(SIMPLE_GAME, research=True)[0], "full")
        self.assertEqual(rubric.decide(TODO_CHANGE, risky=True)[0], "medium")
        self.assertEqual(rubric.decide(MID_APP, task="Do this quickly please")[0], "fast")
        self.assertEqual(rubric.decide(MID_APP, task="one-shot it")[0], "fast")
        self.assertEqual(rubric.decide(MID_APP, task="quickly migrate payments", risky=True)[0], "medium")

    def test_scores_must_cover_every_dimension_with_0_to_2(self):
        self.assertEqual(rubric.valid_scores(SIMPLE_GAME), SIMPLE_GAME)
        self.assertIsNone(rubric.valid_scores(dict(SIMPLE_GAME, screens=3)))
        self.assertIsNone(rubric.valid_scores(dict(SIMPLE_GAME, screens=True)))
        self.assertIsNone(rubric.valid_scores({k: v for k, v in SIMPLE_GAME.items() if k != "external"}))
        self.assertIsNone(rubric.valid_scores(["not", "a", "dict"]))

    def test_tracks_map_to_the_phase_engine_sizes(self):
        self.assertEqual([rubric.SIZE[t] for t in rubric.TRACKS], ["trivial", "medium", "standard"])


if __name__ == "__main__":
    unittest.main()


class StartTrackTests(unittest.TestCase):
    def test_the_start_api_rejects_an_unknown_track_before_any_work(self):
        from unittest import mock
        from engine.server import Engine
        engine = Engine.__new__(Engine)
        with mock.patch.object(Engine, "refresh_agents") as refresh:
            with self.assertRaisesRegex(ValueError, "Track must be auto, fast, medium or full"):
                engine._start_once({"task": "Fix a bug", "track": "huge"})
            refresh.assert_not_called()
