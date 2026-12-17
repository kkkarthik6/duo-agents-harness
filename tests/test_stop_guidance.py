import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace

from engine import broker, task_output
from engine.session import Session

from engine import stop_guidance as guide

REVIEW = ("# Review: build #10 (critic, deep)\n\nREVISE\n\nI read the logs. I did not run the game, because no packages are installed.\n\n"
          "## Required fixes\n- wire resolveContact into step.ts\n")


class StopGuidanceTests(unittest.TestCase):
    def test_missing_dependencies_are_the_build_agents_work(self):
        result = guide.explain("critique", "blocked", "data_missing", REVIEW, {"review_outcomes": {"R5 verification": "Unverified. Install never ran."}})
        self.assertEqual(result["rule"], "Packages or tools are not installed")
        self.assertFalse(result["needs_you"])
        self.assertIn("agent should install", result["steps"][0])
        self.assertIn("Resume", result["steps"][-1])
        self.assertIn("R5 verification", result["why"])
        self.assertNotIn("diagnostic", result["why"])

    def test_verification_can_wait_while_independent_fixes_proceed(self):
        report = REVIEW + "\nBlocked: npm install needs DNS access to registry.npmjs.org. The fixes above do not depend on this."
        assignment = {"kind": "critique", "task_id": "T"}
        reply = task_output.parse(report, assignment)
        self.assertEqual((reply.verdict, reply.outcome), ("REVISE", "progress"))
        blocked = task_output.parse(report.split(" The fixes above")[0], assignment)
        self.assertEqual(blocked.outcome, "blocked")

    def test_negative_blocker_heading_keeps_revision_running(self):
        assignment = {"kind": "critique"}
        report = REVIEW + "\nBlocked: none established. If preflight fails, ask for the exact missing input."
        result = task_output.parse(report, assignment)
        self.assertEqual((result.verdict, result.outcome), ("REVISE", "progress"))
        self.assertFalse(guide.blocked_reason(report))
        self.assertEqual(task_output.parse(report + "\nBlocked: credentials unavailable", assignment).outcome, "blocked")

    def test_saved_blocker_shows_action_and_asks_once(self):
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            message = REVIEW + "\nBlocked: npm install needs DNS access to registry.npmjs.org."
            record = broker.error(run, "T", message)
            old = {"rule": "Task blocked", "why": "Diagnostic reference: " + record + "."}
            state = {"failed_turn": {"task_id": "T", "kind": "critique"}, "blocker": "data_missing"}
            for _ in range(2):
                state["stop"] = old
                Session._restore_blocked_guidance(SimpleNamespace(st=state, dir=run))
            self.assertIn("registry.npmjs.org", state["stop"]["why"])
            self.assertNotIn(record, state["stop"]["why"])
            questions = broker.questions(run)
            self.assertEqual(len(questions), 1)
            self.assertIn("npm install", questions[0]["text"])

    def test_a_plain_revise_verdict_needs_nothing_from_the_person(self):
        result = guide.explain("critique", "blocked", "no_outcome", "REVISE\n\nThe moves are placeholders.\n\n## Required fixes\n- author the moves\n")
        self.assertEqual(result["rule"], "Reviewer asked for changes")
        self.assertFalse(result["needs_you"])
        self.assertIn("Resume", result["next"])

    def test_a_question_from_an_agent_points_to_the_answer(self):
        result = guide.explain("build", "needs_human", None, "Which art style do you want?")
        self.assertTrue(result["needs_you"])
        self.assertIn("answer", result["steps"][0].lower())

    def test_a_known_blocker_uses_its_catalog_step(self):
        result = guide.explain("build", "blocked", "docker_unreachable", "Cannot reach docker.")
        self.assertIn("Docker Desktop", result["steps"][0])
        self.assertTrue(result["needs_you"])

    def test_an_unknown_stop_still_gets_a_step(self):
        result = guide.explain("build", "blocked", None, "")
        self.assertTrue(result["steps"])
        self.assertTrue(result["next"])

    def test_long_reasons_are_clipped(self):
        result = guide.explain("build", "blocked", "data_missing", "x " * 2000)
        self.assertLess(len(result["why"]), 700)


if __name__ == "__main__":
    unittest.main()
