"""OpenSpec lifecycle for full-track runs: git-ignored, gated on ticked tasks, archived when done."""
import datetime
import subprocess
import tempfile
import unittest
from pathlib import Path

from engine import openspec_flow as osf

STATE = {"id": "20261217-1200", "openspec_version": 1, "size": "standard"}
DELTA = """# Delta
## ADDED Requirements
### Requirement: Export
The system SHALL export CSV.
#### Scenario: Export
- **WHEN** the user exports
- **THEN** a CSV is saved

## MODIFIED Requirements
### Requirement: Login
The system SHALL log in with email.
#### Scenario: Email
- **WHEN** an email is entered
- **THEN** the user is signed in

## REMOVED Requirements
### Requirement: Legacy
"""
LIVING = """# app Specification

## Purpose
Old.

## Requirements
### Requirement: Login
The system SHALL log in with a username.

### Requirement: Legacy
Old behaviour.
"""


def write_change(folder, tasks, spec=DELTA):
    (folder / "specs" / "app").mkdir(parents=True)
    (folder / "goal.md").write_text("# Goal\n\n## References\n- Cronometer https://cronometer.com\n")
    (folder / "proposal.md").write_text("# proposal.md\n")
    (folder / "tasks.md").write_text(tasks)
    (folder / "specs" / "app" / "spec.md").write_text(spec)


class OpenSpecTests(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp())

    def test_only_full_track_runs_use_openspec(self):
        self.assertTrue(osf.active(STATE))
        self.assertFalse(osf.active(dict(STATE, size="trivial")))
        self.assertFalse(osf.active({"id": "old", "size": "standard"}))

    def test_git_projects_ignore_openspec_without_changing_tracked_files(self):
        subprocess.run(["git", "init", "-q", str(self.ws)], check=True)
        osf.prepare(self.ws)
        osf.prepare(self.ws)
        exclude = (self.ws / ".git" / "info" / "exclude").read_text().splitlines()
        self.assertEqual(exclude.count("/openspec/"), 1)
        self.assertFalse((self.ws / ".gitignore").exists())
        (self.ws / "openspec" / "specs" / "x.md").write_text("x")
        status = subprocess.run(["git", "-C", str(self.ws), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(status, "")

    def test_a_folder_that_is_not_a_git_project_is_left_alone(self):
        osf.prepare(self.ws)
        self.assertTrue((self.ws / "openspec" / "changes" / "archive").is_dir())
        self.assertFalse((self.ws / ".git").exists())

    def test_review_waits_for_every_task_except_blocked_ones(self):
        folder = osf.change_dir(self.ws, STATE)
        write_change(folder, "## 1. Build\n- [x] 1.1 Screen\n- [ ] 1.2 Export\n- [ ] 1.3 Sync BLOCKED: no API key\n")
        self.assertEqual(osf.open_tasks(folder), ["1.2 Export"])
        self.assertEqual(len(osf.open_tasks(folder, include_blocked=True)), 2)
        self.assertEqual(osf.missing_plan_files(self.ws, STATE), [])
        self.assertIn(str(folder / "references.md"), osf.missing_plan_files(self.ws, STATE, research=True))

    def test_goal_must_point_at_reference_sites_or_screenshots(self):
        folder = osf.change_dir(self.ws, STATE)
        write_change(folder, "- [ ] 1.1 Screen\n")
        (folder / "goal.md").write_text("# Goal\nTrack meals.\n")
        self.assertTrue(any("## References" in m for m in osf.missing_plan_files(self.ws, STATE)))
        (folder / "references").mkdir()
        (folder / "references" / "home.png").write_bytes(b"\x89PNG")
        self.assertEqual(osf.missing_plan_files(self.ws, STATE), [])
        (folder / "references" / "home.png").unlink()
        (folder / "goal.md").write_text("# Goal\n## References\n- MyFitnessPal https://www.myfitnesspal.com\n")
        self.assertEqual(osf.missing_plan_files(self.ws, STATE), [])

    def test_open_deltas_are_listed_with_full_paths_in_order(self):
        for n, tasks in ((2, "- [ ] 1.1 b\n"), (1, "- [x] 1.1 a\n")):
            write_change(osf.change_dir(self.ws, STATE, n), tasks)
        deltas = osf.open_deltas(self.ws, STATE)
        self.assertEqual([d["id"] for d in deltas], ["duo-20261217-1200-fix-1", "duo-20261217-1200-fix-2"])
        self.assertTrue(all(Path(d["path"]).is_absolute() for d in deltas))
        self.assertEqual(deltas[1]["open_tasks"], ["1.1 b"])
        self.assertIn(str((osf.change_dir(self.ws, STATE, 2) / "tasks.md").resolve()), deltas[1]["files"])

    def test_finished_changes_are_merged_into_specs_and_archived(self):
        living = self.ws / "openspec" / "specs" / "app" / "spec.md"
        living.parent.mkdir(parents=True)
        living.write_text(LIVING)
        write_change(osf.change_dir(self.ws, STATE), "- [x] 1.1 done\n")
        write_change(osf.change_dir(self.ws, STATE, 1), "- [ ] 1.1 still open\n")
        done = osf.archive_finished(self.ws, STATE, today=datetime.date(2026, 12, 17))
        self.assertEqual([Path(p).name for p in done], ["2026-12-17-duo-20261217-1200"])
        text = living.read_text()
        self.assertIn("log in with email", text)
        self.assertNotIn("username", text)
        self.assertNotIn("Legacy", text)
        self.assertIn("### Requirement: Export", text)
        self.assertEqual(text.count("### Requirement: Login"), 1)
        self.assertFalse(osf.change_dir(self.ws, STATE).exists())
        self.assertEqual([d["id"] for d in osf.open_deltas(self.ws, STATE)], ["duo-20261217-1200-fix-1"])

    def test_a_new_capability_gets_its_own_spec_file(self):
        write_change(osf.change_dir(self.ws, STATE), "- [x] 1.1 done\n", spec=DELTA.split("## MODIFIED")[0])
        osf.archive_finished(self.ws, STATE)
        text = (self.ws / "openspec" / "specs" / "app" / "spec.md").read_text()
        self.assertTrue(text.startswith("# app Specification"))
        self.assertIn("### Requirement: Export", text)

    def test_review_prompts_scope_later_rounds_to_the_previous_delta(self):
        first = osf.review_prompt(self.ws, STATE)
        self.assertIn("duo-20261217-1200-fix-1", first)
        later = osf.review_prompt(self.ws, dict(STATE, review_rounds=2))
        self.assertIn("Check only the tasks of the previous delta", later)
        self.assertIn("duo-20261217-1200-fix-2", later)
        self.assertIn("fix-3", later)


if __name__ == "__main__":
    unittest.main()


class ReviewLoopTests(unittest.TestCase):
    ROLES = {"lead": "claude", "challenger": "codex", "builder": "claude", "critic": "codex", "verifier": "codex"}

    def critique_done(self, **kw):
        state = dict(STATE, phase="deep", deep_step="critique", last_verdict="REVISE", roles=dict(self.ROLES),
                     agents=["claude", "codex"], round=1, max_rounds=100, chosen="O1", max_review_rounds=2)
        state.update(kw)
        return state

    def test_each_revise_points_the_builder_at_the_new_delta_until_the_limit(self):
        from engine import phases
        state = self.critique_done()
        turns = phases.next_turns(state)
        self.assertEqual((turns[0].kind, state["review_rounds"], state["openspec_fix"]), ("revise", 1, 1))
        self.assertIn("fix-1", osf.build_prompt(self.ws if hasattr(self, "ws") else "/p", state))
        state.update(deep_step="critique", last_verdict="REVISE")
        self.assertEqual(phases.next_turns(state), "stalled")
        self.assertTrue(state["review_limit_reached"])

    def test_the_default_loop_count_is_eight(self):
        from engine import phases
        state = self.critique_done()
        state.pop("max_review_rounds")
        for _ in range(7):
            self.assertIsInstance(phases.next_turns(state), list)
            state.update(deep_step="critique", last_verdict="REVISE")
        self.assertEqual(phases.next_turns(state), "stalled")
        self.assertEqual(state["review_rounds"], osf.DEFAULT_REVIEW_LOOPS)

    def test_quick_tasks_never_count_review_loops(self):
        from engine import phases
        state = self.critique_done(size="trivial")
        phases.next_turns(state)
        self.assertNotIn("review_rounds", state)

    def test_a_fast_agent_can_escalate_once(self):
        from engine import phases
        state = dict(STATE, size="trivial", phase="deep", deep_step="build", escalate_request=True,
                     roles=dict(self.ROLES), agents=["claude"], round=1, max_rounds=100, chosen="O1")
        self.assertEqual(phases.next_turns(state), [])
        self.assertEqual((state["size"], state["escalated"]), ("standard", True))
        self.assertTrue(osf.active(state))


class SessionOpenSpecTests(unittest.TestCase):
    """The full track sends OpenSpec instructions, waits for ticked tasks, and surfaces open deltas."""

    def run_in(self, folder, task="Build me an app to track nutrition with several screens"):
        from unittest import mock
        from engine import config
        from engine.agents import Agent
        from engine.session import Session
        patches = [mock.patch.dict(config.CFG, root=folder, auto_trust=False, triage="auto"),
                   mock.patch.object(config, "DUO_HOME", Path(folder)), mock.patch.object(Session, "launch")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return Session.create(task, [Agent("codex", "Codex", "codex", "codex", "test")])

    def packet(self, run, kind):
        from unittest import mock
        from engine.phases import Turn
        with mock.patch.object(run, "_start_continuation_worker"), mock.patch("engine.session.threading.Thread") as thread:
            run.issue(Turn("codex", "frame" if kind in ("exchange", "plan_review") else "deep", kind))
            text = thread.call_args.kwargs["args"][1]
        run.st["pending"].pop()
        return text

    def test_full_track_assignments_use_the_projects_openspec_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            run = self.run_in(folder)
            self.assertTrue(osf.active(run.st))
            self.assertEqual(run.st["max_review_rounds"], 8)
            change = str(osf.change_dir(run.ws, run.st))
            plan = self.packet(run, "exchange")
            self.assertIn(change, plan)
            self.assertIn("goal.md", plan)
            self.assertIn("references/", plan)
            self.assertIn("KISS", plan)
            self.assertTrue((run.ws / "openspec" / "changes" / "archive").is_dir())
            self.assertIn("Review the OpenSpec change", self.packet(run, "plan_review"))
            self.assertIn("Code review 1", self.packet(run, "critique"))

    def test_a_plan_reply_is_checked_for_its_openspec_files(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            run = self.run_in(folder)
            (run.dir / "plan.md").write_text("plan")
            reply = SimpleNamespace(errors=[], prose="plan", stage_requests=[], verdict=None, outcome="completed",
                                    freeform=True, complete=None)
            with __import__("unittest").mock.patch("engine.session.bounds.check", return_value=[]):
                probs, _, _ = run._problems({"kind": "exchange", "phase": "frame", "agent": "codex"}, reply, [])
            self.assertTrue(any("OpenSpec plan files" in x for x in probs), probs)
            write_change(osf.change_dir(run.ws, run.st), "- [ ] 1.1 Build\n")
            with __import__("unittest").mock.patch("engine.session.bounds.check", return_value=[]):
                probs, _, _ = run._problems({"kind": "exchange", "phase": "frame", "agent": "codex"}, reply, [])
            self.assertFalse(any("OpenSpec" in x for x in probs), probs)

    def test_review_limit_lists_every_open_delta_with_its_full_path(self):
        with tempfile.TemporaryDirectory() as folder:
            run = self.run_in(folder)
            write_change(osf.change_dir(run.ws, run.st, 1), "- [ ] 1.1 fix export\n")
            run.st.update(status="waiting", paused=True, review_limit_reached=True, review_rounds=8)
            reason = run.stop_reason()
            delta = str(osf.change_dir(run.ws, run.st, 1).resolve())
            self.assertEqual(reason["rule"], "Review limit reached")
            self.assertIn(delta, reason["why"])
            self.assertEqual([d["path"] for d in run.view()["open_deltas"]], [delta])
            run.update_settings({"max_review_rounds": 12})
            self.assertNotIn("review_limit_reached", run.st)


class MediumTrackTests(unittest.TestCase):
    """Medium track: an OpenSpec plan without references or plan review, a build, and exactly one review."""
    MEDIUM = dict(STATE, size="medium")

    def test_the_plan_goes_straight_to_build_without_plan_review(self):
        from engine import phases
        state = dict(self.MEDIUM, phase="frame", role_plan_step="draft", roles=dict(ReviewLoopTests.ROLES),
                     agents=["claude", "codex"], max_rounds=100, accepted_plan_signature="sig")
        self.assertEqual(phases.next_turns(state), [])
        self.assertEqual((state["phase"], state["plan_verdict"]), ("decide", "APPROVED"))

    def test_a_plan_that_was_never_accepted_gets_the_bounded_plan_review(self):
        from engine import phases
        state = dict(self.MEDIUM, phase="frame", role_plan_step="draft", roles=dict(ReviewLoopTests.ROLES),
                     agents=["claude", "codex"], max_rounds=100)
        self.assertEqual([t.kind for t in phases.next_turns(state)], ["plan_review"])

    def test_the_plan_needs_no_goal_file_or_references(self):
        ws = Path(tempfile.mkdtemp())
        folder = osf.change_dir(ws, self.MEDIUM)
        write_change(folder, "- [ ] 1.1 Add export\n")
        (folder / "goal.md").unlink()
        self.assertEqual(osf.missing_plan_files(ws, self.MEDIUM), [])
        prompt = osf.plan_prompt(ws, self.MEDIUM)
        self.assertIn("medium track", prompt)
        self.assertNotIn("references/", prompt)
        self.assertIn("proposal.md", osf.review_prompt(ws, self.MEDIUM))

    def test_one_review_then_its_findings_go_to_the_user_as_a_delta(self):
        from engine import phases
        state = dict(self.MEDIUM, phase="deep", deep_step="critique", last_verdict="REVISE",
                     roles=dict(ReviewLoopTests.ROLES), agents=["claude", "codex"], round=1, max_rounds=100,
                     chosen="O1", max_review_rounds=osf.MEDIUM_REVIEW_LOOPS)
        self.assertEqual(phases.next_turns(state), "stalled")
        self.assertEqual((state["review_rounds"], state["openspec_fix"]), (1, 1))
        self.assertTrue(state["review_limit_reached"])

    def test_the_router_choosing_medium_creates_a_medium_run(self):
        from unittest import mock
        from engine import config, initial_planning
        from engine.agents import Agent
        from engine.session import Session
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(config.CFG, root=folder, auto_trust=False, triage="auto"), \
                mock.patch.object(config, "DUO_HOME", Path(folder)), mock.patch.object(Session, "launch"), \
                mock.patch.object(initial_planning, "select", return_value=TrackChoiceTests().scored(4)):
            run = Session.create("Add CSV export and import to the settings screen", [Agent("codex", "Codex", "codex", "codex", "t")])
            self.assertEqual((run.st["size"], run.st["max_review_rounds"]), ("medium", 1))
            self.assertTrue(osf.active(run.st))


class RouterTests(unittest.TestCase):
    SCORES = dict(screens=0, features=1, footprint=1, choices=1, external=1, checkability=0)

    def route(self, answer):
        from unittest import mock
        from engine import initial_planning, model_catalog, helper
        agent = mock.Mock(id="codex", capability_check={"ready": True})
        with mock.patch.object(model_catalog, "candidates", return_value=[{"cli": "codex", "id": "small"}]), \
                mock.patch.object(helper, "run_cli", return_value=(True, answer)):
            return initial_planning.select("task", [agent])

    def test_the_router_returns_labels_scores_and_flags(self):
        import json
        route = self.route("```json\n" + json.dumps({"labels": ["game"], "scores": self.SCORES, "research": False, "risky": True}) + "\n```")
        self.assertEqual((route["profiles"], route["scores"], route["risky"]), (["game"], self.SCORES, True))

    def test_bad_scores_or_labels_use_the_keyword_fallback(self):
        import json
        for bad in ({"labels": ["game"], "scores": dict(self.SCORES, screens=5)}, {"labels": ["direct"], "scores": self.SCORES},
                    {"labels": ["game"]}, ["game"]):
            self.assertEqual(self.route(json.dumps(bad))["source"], "local fallback", bad)


class TrackChoiceTests(unittest.TestCase):
    def track(self, route, task="Add a thing", task_type=None, override=None, **cfg):
        from unittest import mock
        from engine import config
        from engine.session import Session
        with mock.patch.dict(config.CFG, dict({"triage": "auto"}, **cfg)):
            return Session._track(task, task_type, route, override)

    def scored(self, total):
        keys = ["screens", "features", "footprint", "choices", "external", "checkability"]
        scores = {k: 0 for k in keys}
        for i in range(total):
            scores[keys[i % 6]] += 1
        return {"profiles": ["app"], "scores": scores, "research": False, "risky": False, "source": "small"}

    def test_scores_pick_fast_medium_or_full(self):
        self.assertEqual([self.track(self.scored(n))[0] for n in (0, 3, 4, 5, 9)],
                         ["trivial", "trivial", "medium", "standard", "standard"])
        self.assertIn("Fast track: Score 3 of 12", self.track(self.scored(3))[1])

    def test_thresholds_come_from_settings(self):
        self.assertEqual(self.track(self.scored(5), track_medium_max=6)[0], "medium")

    def test_your_override_wins_even_without_scores(self):
        fallback = {"profiles": ["general"], "source": "your track choice"}
        self.assertEqual(self.track(fallback, override="fast")[0], "trivial")
        self.assertEqual(self.track(self.scored(0), override="full")[0], "standard")
        self.assertEqual(self.track(fallback, override="medium", triage="full")[0], "medium")

    def test_research_and_triage_off_go_full(self):
        self.assertEqual(self.track(self.scored(0), task_type="research")[0], "standard")
        self.assertEqual(self.track(self.scored(0), triage="full"), ("standard", "triage is off"))

    def test_without_a_router_answer_keywords_decide(self):
        self.assertEqual(self.track({"profiles": ["direct"], "source": "local fallback"}, "Fix the typo")[0], "trivial")
        self.assertEqual(self.track({"profiles": ["app"], "source": "local fallback"}, "Build an app")[0], "standard")


class BuildDoneTests(unittest.TestCase):
    """On OpenSpec tracks the ticked tasks.md, not the handoff wording, decides when review starts."""

    def accept_build(self, tasks):
        from unittest import mock
        from engine import session
        from tests.test_progress_policy import st
        root = Path(tempfile.mkdtemp())
        run = root / ".duo" / "test"
        (run / "replies").mkdir(parents=True)
        state = st(id="20261217-000000-x", workspace=str(root), duo_dir=str(run), task="Add due dates", size="medium",
                   openspec_version=1, phase="deep", deep_step="build", entries=[], pending=[], handoff_log=[],
                   status="running", paused=False)
        write_change(osf.change_dir(root, state), tasks)
        engine = session.Session(state)
        assignment = dict(kind="build", phase="deep", agent="codex", task_id="T1", n=4, file="replies/build.md", issued_at=1, base={})
        text = "# Builder handoff\n- **Stage result:** 8 tests passed.\n- **Stage remaining:** No implementation work remains.\n"
        with mock.patch.object(engine, "save"), mock.patch("engine.session.orch.output_errors", return_value=[]):
            engine.accept(assignment, text)
        return engine.st

    def test_every_task_ticked_starts_review_whatever_the_wording(self):
        self.assertTrue(self.accept_build("- [x] 1.1 Add --due\n- [x] 1.2 Tests\n")["ready_for_review"])

    def test_an_open_task_keeps_the_build_going(self):
        self.assertFalse(self.accept_build("- [x] 1.1 Add --due\n- [ ] 1.2 Tests\n")["ready_for_review"])

    def test_a_blocked_task_goes_to_the_reviewer_instead_of_another_revise(self):
        state = self.accept_build("- [x] 1.1 Add --due\n- [ ] 1.2 Review BLOCKED: no reviewer\n")
        self.assertTrue(state["ready_for_review"])
        self.assertIn("blocked task(s) go to review", state["entries"][-1]["summary"])

    def test_plans_leave_reviewing_to_duo(self):
        ws = Path(tempfile.mkdtemp())
        for size in ("medium", "standard"):
            self.assertIn("Do not add review or approval tasks", osf.plan_prompt(ws, dict(STATE, size=size)))
