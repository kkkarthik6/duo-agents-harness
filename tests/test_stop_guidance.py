import unittest

from engine import stop_guidance as guide

REVIEW = ("# Review: build #10 (critic, deep)\n\nREVISE\n\nI read the logs. I did not run the game, because no packages are installed.\n\n"
          "## Required fixes\n- wire resolveContact into step.ts\n")


class StopGuidanceTests(unittest.TestCase):
    def test_a_reviewer_that_could_not_run_anything_because_packages_are_missing_tells_the_person_to_install(self):
        result = guide.explain("critique", "blocked", "data_missing", REVIEW, {"review_outcomes": {"R5 verification": "Unverified. Install never ran."}}, "error-1")
        self.assertEqual(result["rule"], "Packages or tools are not installed")
        self.assertTrue(result["needs_you"])
        self.assertIn("npm install", result["steps"][0])
        self.assertIn("Resume", result["steps"][-1])
        self.assertIn("R5 verification", result["why"])
        self.assertIn("error-1", result["why"])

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
