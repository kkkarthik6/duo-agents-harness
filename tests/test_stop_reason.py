import unittest
from types import SimpleNamespace

from unittest.mock import Mock

from engine import phases, session
from engine.server import Engine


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

    def test_override_continues_once_and_dispatches_a_revision(self):
        state = dict(status="waiting", paused=True, phase="deep", deep_step="critique",
                     round=3, max_rounds=8, roles={"builder": "codex"}, chosen="O1",
                     agents=["codex", "claude"], last_verdict="REVISE", repeat_defect=True,
                     entries=[{"kind": "critique", "summary": "One source is missing."}])
        run = Mock(spec=session.Session)
        run.st = state
        run.stop_reason.side_effect = lambda: reason(state)
        run.control.side_effect = lambda action: session.Session.control(run, action)
        engine = Mock(spec=Engine)
        engine.sessions = {"sample": run}
        engine.managed.return_value = engine.sessions
        engine._open.return_value = run
        self.assertEqual(reason(state)["why"], "One source is missing.")
        self.assertTrue(reason(state)["retry_guard"])
        Engine.continue_run(engine, "sample", retry_guard="Repeated review finding")
        self.assertEqual(state["status"], "running")
        self.assertEqual(phases.next_turns(state)[0].kind, "revise")
        with self.assertRaises(ValueError):
            Engine.continue_run(engine, "sample", retry_guard="Repeated review finding")
        run.add_entry.assert_called_once()

    def test_review_override_checks_turn_then_runs_smoke_and_verifier(self):
        state = dict(status="waiting", paused=True, phase="deep", deep_step="critique",
                     round=6, max_rounds=100, roles={"verifier": "checker"}, chosen="O1",
                     agents=["builder", "checker"], last_verdict="REVISE", repeat_defect=True,
                     sandbox_on=True, entries=[{"kind": "critique", "n": 27, "summary": "Timestamp mismatch."}])
        run = Mock(spec=session.Session)
        run.st = state
        run.stop_reason.side_effect = lambda: reason(state)
        run.control.side_effect = lambda action: session.Session.control(run, action)
        engine = Mock(spec=Engine)
        engine.sessions = engine.managed.return_value = {"sample": run}
        engine._open.return_value = run
        self.assertEqual(reason(state)["review_turn"], 27)
        with self.assertRaises(ValueError):
            Engine.continue_run(engine, "sample", retry_guard="Repeated review finding", review_turn=25)
        Engine.continue_run(engine, "sample", retry_guard="Repeated review finding", review_turn=27)
        self.assertEqual(phases.next_turns(state), "gate:smoke")
        state["gate_result"] = {"ok": True}
        self.assertEqual(phases.next_turns(state)[0].kind, "verify")
        self.assertEqual(state["last_verdict"], "REVISE")
        self.assertFalse(state.get("verify_after_override"))

    def test_security_and_round_limits_do_not_offer_override(self):
        state = dict(status="waiting", paused=True, phase="deep", round=1, max_rounds=5, repeat_defect=True)
        for change in ({"sec_blocked": True}, {"round": 5}, {"stop": {"rule": "Permission required"}}):
            with self.subTest(change=change):
                self.assertFalse(reason(dict(state, **change)).get("retry_guard"))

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
