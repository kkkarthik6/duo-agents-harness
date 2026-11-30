import unittest
from types import SimpleNamespace

from engine import phases, session


def reason(st):
    return session.Session.stop_reason(SimpleNamespace(st=st))


class StopReasonTests(unittest.TestCase):
    def test_resume_after_repeated_finding_dispatches_revision(self):
        state = dict(status="waiting", paused=True, phase="deep", deep_step="critique",
                     round=3, max_rounds=8, agents=["codex", "claude"], chosen="O1",
                     roles={"builder": "codex", "critic": "claude"}, last_verdict="REVISE",
                     repeat_defect=True, loop_reason="The stance target is missing.",
                     review_prints=[["stance"]] * 3, review_run=3, pending=[])
        self.assertEqual(reason(state)["why"], "The stance target is missing.")
        session.Session.control(SimpleNamespace(st=state, save=lambda: None), "resume")
        self.assertEqual(phases.next_turns(state)[0].kind, "revise")
        self.assertEqual(state["review_run"], 0)
        self.assertEqual(state["max_rounds"], 8)

    def test_only_explicit_pause_names_user(self):
        state = dict(status="running", paused=False)
        session.Session.control(SimpleNamespace(st=state, save=lambda: None), "pause")
        self.assertEqual(reason(state)["rule"], "Paused by you")
        self.assertEqual(reason(dict(status="waiting", paused=True))["rule"], "Run paused")

    def test_no_progress_guard_names_the_count(self):
        r = reason({"status": "waiting", "paused": True, "stall": 2, "phase": "deep", "round": 3, "max_rounds": 40, "detail": ""})
        self.assertEqual(r["rule"], "No-progress guard")
        self.assertIn("count: 2 of 2", r["why"])

    def test_round_limit_names_the_round_and_limit(self):
        r = reason({"status": "waiting", "paused": True, "stall": 0, "phase": "deep", "round": 40, "max_rounds": 40, "detail": ""})
        self.assertEqual(r["rule"], "Round limit")
        self.assertIn("Round 40 of 40", r["why"])

    def test_verify_failures(self):
        r = reason({"status": "waiting", "paused": True, "stall": 0, "phase": "verify", "verify_failures": 2, "round": 1, "max_rounds": 40, "detail": ""})
        self.assertEqual(r["rule"], "Verify failed twice")

    def test_running_run_has_no_reason(self):
        self.assertIsNone(reason({"status": "running", "paused": False, "stall": 1, "phase": "deep", "round": 2, "max_rounds": 40, "detail": ""}))


if __name__ == "__main__":
    unittest.main()
