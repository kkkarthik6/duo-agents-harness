import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine import loop_judge, phases, repeat_defect, task_output, tmux as tmuxmod

REVIEW = "REVISE. The index generator index() writes link destinations with unescaped spaces. %d BROKEN lines."


class RepeatDefectTests(unittest.TestCase):
    def test_markdown_stage_remaining_is_not_a_completed_delivery(self):
        for label in ("**Stage remaining:**", "- **Stage remaining:**", "Stage remaining:"):
            with self.subTest(label=label):
                self.assertFalse(task_output.parse(label + " Citation checks are open.", {"kind":"revise"}).complete)
                self.assertTrue(task_output.parse(label + " None.", {"kind":"revise"}).complete)

    def test_an_explained_none_is_still_a_finished_stage(self):
        note = "- **Stage remaining:** None. This command-line tool has no graphical screen, so no PNG capture applies."
        self.assertTrue(task_output.parse(note, {"kind": "build"}).complete)
        self.assertTrue(task_output.parse("Stage remaining: Nothing; all tasks are ticked.", {"kind": "build"}).complete)
        for unfinished in ("Stage remaining: None of the tests ran yet.", "Stage remaining: Nothing passes the date check."):
            self.assertFalse(task_output.parse(unfinished, {"kind": "build"}).complete, unfinished)

    def test_markdown_findings_exclude_the_recurring_external_blocker(self):
        self.assertEqual(repeat_defect.required_fixes("**Required fixes**\n1. Fix A.\n\n**Blocked:** B."), "1. Fix A.")

    def test_one_independent_action_before_repeat_stop(self):
        entry = {"kind":"critique", "verdict":"REVISE", "outcome":"progress",
                 "prose":"**Next:** The builder can verify the citations offline."}
        state = dict(phase="deep", deep_step="critique", roles={"builder":"codex"}, agents=["codex"],
                     chosen="O1", round=2, max_rounds=8, repeat_defect=True, entries=[entry])
        self.assertEqual(phases.next_turns(state)[0].kind, "revise")
        self.assertEqual(state["independent_build_action"], "The builder can verify the citations offline.")
        state.update(repeat_defect=True, deep_step="critique")
        self.assertEqual(phases.next_turns(state), "stalled")
        state.update(review_recovery_used=False, sec_blocked=True)
        self.assertEqual(phases.next_turns(state), "stalled")

    def prints(self, *texts):
        return [repeat_defect.fingerprint(t) for t in texts]

    def test_the_same_defect_with_changing_counts_is_a_loop(self):
        self.assertTrue(repeat_defect.looping(self.prints(*[REVIEW % n for n in (148632, 150200, 151000)])))

    def test_two_repeats_are_not_yet_a_loop(self):
        self.assertFalse(repeat_defect.looping(self.prints(REVIEW % 1, REVIEW % 2)))

    def test_different_defects_are_not_a_loop(self):
        other = "REVISE. The parser drops the last row when the file has no trailing newline."
        self.assertFalse(repeat_defect.looping(self.prints(REVIEW % 1, other, REVIEW % 2)))

    def test_the_phase_engine_stops_instead_of_revising_again(self):
        state = {"phase": "deep", "deep_step": "critique", "round": 5, "max_rounds": 100, "last_verdict": "REVISE",
                 "roles": {"builder": "codex", "critic": "claude"}, "agents": ["codex", "claude"], "chosen": "O1", "size": "standard",
                 "review_prints": self.prints(*[REVIEW % n for n in (1, 2, 3)])}
        self.assertEqual(phases.next_turns(state), "stalled")
        self.assertTrue(state["repeat_defect"])


class IndexLinkTests(unittest.TestCase):
    def test_paths_with_spaces_become_valid_link_destinations(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "output" / "task 1"
            folder.mkdir(parents=True)
            (folder / "replies").mkdir()
            task_output.index(root, folder, {"task_id": "t1", "kind": "build", "reply_path": str(folder / "replies" / "reply 1.md")},
                              ["output/task 1/my file (v2).md"])
            text = (folder / "handoffs.md").read_text()
            self.assertIn("(replies/reply%201.md)", text)
            self.assertNotIn(" ", text.split("](")[2].split(")")[0])


class SplitFallbackTests(unittest.TestCase):
    def test_a_full_window_gets_a_new_window_instead_of_failing(self):
        def fake(*args, check=True):
            if args[0] == "split-window":
                raise RuntimeError("tmux split-window failed: no space for a new pane")
            return "%9\n"
        with mock.patch.object(tmuxmod, "tmux", side_effect=fake) as t:
            self.assertEqual(tmuxmod.split("%1", "/tmp", "cmd"), "%9")
            self.assertEqual(t.call_args[0][0], "new-window")

    def test_other_errors_still_fail(self):
        with mock.patch.object(tmuxmod, "tmux", side_effect=RuntimeError("tmux split-window failed: can't find pane")):
            with self.assertRaises(RuntimeError):
                tmuxmod.split("%1", "/tmp", "cmd")


if __name__ == "__main__":
    unittest.main()


class LoopJudgeTests(unittest.TestCase):
    ENTRIES = [{"n": i, "kind": k, "prose": "%s %d" % (k, i)} for i, k in
               enumerate(["build", "critique", "revise", "critique", "revise", "critique", "revise"], 1)]

    def test_it_asks_at_the_third_revise_then_every_third_one_after(self):
        self.assertEqual([n for n in range(1, 10) if loop_judge.due(n)], [3, 6, 9])

    def test_the_prompt_holds_the_last_three_reviews_and_the_replies_between(self):
        text = loop_judge.prompt(self.ENTRIES)
        self.assertEqual(text.count("--- CRITIQUE"), 3)
        self.assertIn("--- REVISE #7", text)
        self.assertNotIn("--- BUILD", text)

    def test_late_findings_and_builder_evidence_reach_the_judge(self):
        entries = [{"kind": kind, "n": n, "prose": "context " * 500 + evidence}
                   for n, (kind, evidence) in enumerate([("critique", "Correct row 30."),
                                                         ("revise", "Verified previous fixes."),
                                                         ("critique", "Correct row 18.")])]
        text = loop_judge.prompt(entries)
        for entry in entries:
            self.assertIn(entry["prose"], text)

    def test_review_acknowledges_prior_fix_and_identifies_new_row(self):
        def review(n, line):
            return dict(n=n, kind="critique", prose=f"## Outcomes\n- Turn {n-2} fix: Achieved.\n"
                        f"## Required fix\nCorrect `contents.md` line {line} and check the timestamp.")
        entries = [review(23, 12), review(25, 30), review(27, 18)]
        self.assertTrue(loop_judge.confirmed_progress(entries))
        self.assertFalse(loop_judge.confirmed_progress(entries[:2] + [review(27, 12)]))
        self.assertFalse(loop_judge.confirmed_progress(entries[:2] + [review(27, 30)]))
        self.assertFalse(repeat_defect.looping([repeat_defect.fingerprint(e["prose"]) for e in entries]))

    def test_only_a_clear_loop_answer_stops_the_run(self):
        self.assertEqual(loop_judge.parse("LOOP: the index defect is outside the project; the owner must patch it"),
                         (True, "the index defect is outside the project; the owner must patch it"))
        self.assertEqual(loop_judge.parse("`LOOP: same defect`"), (True, "same defect"))
        for text in ("PROGRESS", "", "maybe a loop?", "I could not tell", "LOOP?", "LOOPING is unlikely", "LOOP:", "PROGRESS\nLOOP: maybe"):
            self.assertEqual(loop_judge.parse(text), (False, ""), text)

    def test_the_judge_uses_the_first_cli_that_answers(self):
        calls = []

        def ask(cli, cwd, prompt, **kw):
            calls.append(cli)
            return (cli == "claude", "LOOP: stuck") if cli == "claude" else (False, "not signed in")
        with mock.patch.object(loop_judge.helper, "model_routes", return_value=[("codex", None), ("claude", None)]):
            self.assertEqual(loop_judge.judge({"entries": self.ENTRIES, "agents": ["codex", "claude"]}, "/tmp", "/tmp", ask), (True, "stuck"))
        self.assertEqual(calls, ["codex", "claude"])

    def test_no_answer_means_the_run_carries_on(self):
        with mock.patch.object(loop_judge.helper, "model_routes", return_value=[("codex", None)]):
            self.assertEqual(loop_judge.judge({"entries": self.ENTRIES, "agents": ["codex"]}, "/tmp", "/tmp",
                                              lambda *a, **k: (False, "timeout")), (False, ""))

    def test_the_phase_engine_honours_a_judge_verdict(self):
        state = {"phase": "deep", "deep_step": "critique", "round": 5, "max_rounds": 100, "last_verdict": "REVISE",
                 "roles": {"builder": "codex", "critic": "claude"}, "agents": ["codex", "claude"], "chosen": "O1", "size": "standard",
                 "review_prints": [], "repeat_defect": True}
        self.assertEqual(phases.next_turns(state), "stalled")
