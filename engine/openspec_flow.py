"""OpenSpec lifecycle for full-track runs, kept in the project's own openspec/ folder.

A run's change lives at openspec/changes/duo-<run id>/ with goal.md (and references.md for research),
proposal.md, tasks.md and specs/<capability>/spec.md deltas. Each code review that finds defects writes
a delta change, duo-<run id>-fix-<n>/, that the builder implements. When the run is approved, finished
changes are merged into openspec/specs/ and moved to openspec/changes/archive/.
The folder is git-ignored locally (.git/info/exclude), so the user's tracked files never change.
"""
import datetime
import re
import shutil
import subprocess
from pathlib import Path

VERSION = 1
DEFAULT_REVIEW_LOOPS = 8
MEDIUM_REVIEW_LOOPS = 1      # medium track: plan, build and one review; findings become a delta for the user
EXCLUDE_LINE = "/openspec/"
LINK = re.compile(r"https?://\S+")
IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".gif")
TASK = re.compile(r"^\s*[-*]\s*\[( |x|X)\]\s*(.+)$")
REQUIREMENT = re.compile(r"^###\s+Requirement:\s*(.+?)\s*$")
SECTION = re.compile(r"^##\s+(ADDED|MODIFIED|REMOVED)\s+Requirements\s*$", re.I)

SIMPLICITY = ("Follow KISS and YAGNI: build the simplest thing that meets the goal. Add no abstractions, settings, "
              "layers or features that the goal does not need.")


def active(state):
    """OpenSpec applies to full-track runs only."""
    return state.get("openspec_version") == VERSION and state.get("size") != "trivial"


def medium(state):
    return state.get("size") == "medium"


def goal_file(state):
    """Where the run's goal is written: goal.md on the full track, proposal.md on the medium track."""
    return "proposal.md" if medium(state) else "goal.md"


def change_id(state):
    return "duo-" + str(state["id"])


def changes_dir(ws):
    return Path(ws) / "openspec" / "changes"


def change_dir(ws, state, fix=None):
    name = change_id(state) + ("-fix-%d" % fix if fix else "")
    return changes_dir(ws) / name


def prepare(ws):
    """Create the openspec folders and keep them out of git without touching tracked files."""
    root = Path(ws) / "openspec"
    (root / "specs").mkdir(parents=True, exist_ok=True)
    (root / "changes" / "archive").mkdir(parents=True, exist_ok=True)
    git_exclude(ws)
    return root


def git_exclude(ws, run=subprocess.run):
    try:
        out = run(["git", "-C", str(ws), "rev-parse", "--git-path", "info/exclude"],
                  capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if out.returncode != 0 or not out.stdout.strip():
        return False                                     # not a git project
    exclude = Path(out.stdout.strip())
    exclude = exclude if exclude.is_absolute() else Path(ws) / exclude
    exclude.parent.mkdir(parents=True, exist_ok=True)
    current = exclude.read_text() if exclude.exists() else ""
    if EXCLUDE_LINE not in current.splitlines():
        exclude.write_text(current + ("" if current.endswith("\n") or not current else "\n") + EXCLUDE_LINE + "\n")
    return True


def open_tasks(folder, include_blocked=False):
    """Unticked tasks in a change's tasks.md. A task marked BLOCKED: <reason> does not hold up review,
    but it is still unfinished, so include_blocked=True counts it (used before archiving)."""
    path = Path(folder) / "tasks.md"
    if not path.is_file():
        return ["tasks.md is missing"]
    return [m[2].strip() for line in path.read_text(errors="replace").splitlines()
            if (m := TASK.match(line)) and m[1] == " " and (include_blocked or "BLOCKED:" not in m[2])]


def missing_plan_files(ws, state, research=False):
    folder = change_dir(ws, state)
    if medium(state):
        needed = ["proposal.md", "tasks.md"]
    else:
        needed = ["goal.md", "proposal.md", "tasks.md"] + (["references.md"] if research else [])
    missing = [name for name in needed if not (folder / name).is_file()]
    if not any((folder / "specs").glob("*/spec.md")):
        missing.append("specs/<capability>/spec.md")
    if not medium(state) and (folder / "goal.md").is_file() and not has_references(folder):
        missing.append("goal.md ## References: reference websites or apps with links, or screenshots in references/")
    if (folder / "tasks.md").is_file() and not any(TASK.match(l) for l in (folder / "tasks.md").read_text().splitlines()):
        missing.append("numbered checkbox tasks in tasks.md")
    return [str(folder / name) for name in missing]


def has_references(folder):
    """goal.md points at the end result: a reference link, or a screenshot saved in references/."""
    folder = Path(folder)
    shots = folder / "references"
    return bool(LINK.search((folder / "goal.md").read_text(errors="replace")) or
                (shots.is_dir() and any(f.suffix.lower() in IMAGES for f in shots.iterdir())))


def current_change(ws, state):
    fix = state.get("openspec_fix")
    return change_dir(ws, state, fix)


def plan_prompt(ws, state, research=False):
    folder = change_dir(ws, state)
    if medium(state):
        return ("# OpenSpec plan (medium track: plan, build, one review)\nWrite the plan as an OpenSpec change in `%s`: "
                "`proposal.md` with the goal, how success is checked, and what changes; `tasks.md` as numbered "
                "checkbox tasks (`- [ ] 1.1 ...`) grouped by section (`## 1. ...`); and `specs/<capability>/spec.md` "
                "deltas with `## ADDED Requirements` or `## MODIFIED Requirements`, each `### Requirement: <name>` "
                "with at least one `#### Scenario:` using **WHEN** and **THEN**. No references or plan review are "
                "needed. Put every piece of work in tasks.md; testing tasks come last. Do not add review or approval tasks: Duo's review stage reviews the work. " % folder + SIMPLICITY + "\n")
    lit = ("Before the goal, do a literature review: save `references.md` with one line per paper: its name, its link, "
           "and one line on why it matters. Authors and citation details are not needed. " if research else "")
    return ("# OpenSpec plan\nWrite the plan as an OpenSpec change in `%s`. " % folder + lit +
            "First write `goal.md`: the end goal, how success is checked, and what is out of scope. Add a "
            "`## References` section that points at what the end result should look like: 3-5 reference websites, "
            "apps or products with a link each and what to take from it, plus screenshots of them saved in "
            "`references/` inside the change folder and embedded in goal.md (`![name](references/name.png)`); "
            "save reference images here, not in another References folder. "
            "If a screenshot cannot be captured, keep the link and say why. Then write `proposal.md` (why and what changes), "
            "`tasks.md` as numbered checkbox tasks (`- [ ] 1.1 ...`) grouped by section (`## 1. ...`), and one "
            "`specs/<capability>/spec.md` per capability with `## ADDED Requirements`, each `### Requirement: <name>` "
            "stating what the system SHALL do and at least one `#### Scenario:` with **WHEN** and **THEN** lines. "
            "Put every piece of work in tasks.md; testing tasks come last. Do not add review or approval tasks: Duo's review stage reviews the work. " + SIMPLICITY + "\n")


def plan_review_prompt(ws, state):
    return ("Review the OpenSpec change at `%s` against goal.md. REVISE when goal.md lacks a checkable end goal, "
            "or a References section pointing at reference websites or apps (links) or screenshots of the end result, when tasks are not numbered checkboxes covering all work, when a requirement has no "
            "scenario, or when the plan adds scope or complexity the goal does not need (KISS, YAGNI). "
            "Do not ask for extras beyond the goal.\n" % change_dir(ws, state))


def build_prompt(ws, state):
    folder = current_change(ws, state)
    return ("Implement every task in `%s/tasks.md` and tick each one (`- [x]`) as it is done. Review starts only "
            "when no box is left unticked; mark a task you cannot do as `- [ ] ... BLOCKED: <reason>`. " % folder +
            SIMPLICITY + "\n")


def review_prompt(ws, state):
    n = state.get("review_rounds", 0) + 1
    delta = change_dir(ws, state, n)
    scope = ("Check every requirement of `%s` against `%s/%s`. " % (change_dir(ws, state), change_dir(ws, state), goal_file(state))
             if n == 1 else
             "Check only the tasks of the previous delta `%s` and any regressions it caused. Do not raise new scope. "
             % change_dir(ws, state, n - 1))
    return ("# Code review %d\n" % n + scope +
            "If everything required is met, reply APPROVED. Otherwise write a delta change at `%s` with "
            "`proposal.md`, `tasks.md` (numbered checkbox tasks for each required fix) and `specs/<capability>/spec.md` "
            "using `## ADDED Requirements` or `## MODIFIED Requirements`, then reply REVISE. Treat over-engineering "
            "(KISS, YAGNI) as a defect. List ideas outside goal.md as optional in proposal.md; they never block approval.\n"
            % delta)


def open_deltas(ws, state):
    """Delta changes of this run that still exist (not archived), with full paths and unticked tasks."""
    base = change_id(state) + "-fix-"
    root = changes_dir(ws)
    if not root.is_dir():
        return []
    out = []
    for folder in sorted(root.glob(base + "*"), key=lambda p: int(p.name.rsplit("-", 1)[-1]) if p.name.rsplit("-", 1)[-1].isdigit() else 0):
        if not folder.is_dir():
            continue
        proposal = folder / "proposal.md"
        title = next((l.lstrip("# ").strip() for l in proposal.read_text(errors="replace").splitlines()
                      if l.startswith("#")), folder.name) if proposal.is_file() else folder.name
        tasks = open_tasks(folder)
        out.append({"id": folder.name, "path": str(folder.resolve()), "title": title, "open_tasks": tasks,
                    "files": [str(p.resolve()) for p in sorted(folder.rglob("*.md"))]})
    return out


# ------------------------------------------------------------------ archive
def _blocks(text):
    """Requirement blocks by name, in order: {name: block text}."""
    blocks, name, lines = {}, None, []
    for line in text.splitlines():
        m = REQUIREMENT.match(line)
        if m or line.startswith("## "):
            if name:
                blocks[name] = "\n".join(lines).rstrip() + "\n"
            name, lines = (m[1], [line]) if m else (None, [])
        elif name:
            lines.append(line)
    if name:
        blocks[name] = "\n".join(lines).rstrip() + "\n"
    return blocks


def _sections(delta_text):
    out, kind, chunk = {}, None, []
    for line in delta_text.splitlines():
        m = SECTION.match(line)
        if m or (line.startswith("## ") and kind):
            if kind:
                out[kind] = _blocks("\n".join(chunk))
            kind, chunk = (m[1].upper(), []) if m else (None, [])
        elif kind:
            chunk.append(line)
    if kind:
        out[kind] = _blocks("\n".join(chunk))
    return out


def merge_spec(target, delta_text, capability):
    """Apply one delta spec to the living spec: ADDED and MODIFIED replace or append by name, REMOVED deletes."""
    target = Path(target)
    current = target.read_text() if target.is_file() else (
        "# %s Specification\n\n## Purpose\nBuilt by Duo runs.\n\n## Requirements\n" % capability)
    head, _, body = current.partition("## Requirements")
    blocks = _blocks("## Requirements\n" + body)
    changes = _sections(delta_text)
    for name in changes.get("REMOVED", {}):
        blocks.pop(name, None)
    for kind in ("MODIFIED", "ADDED"):
        blocks.update(changes.get(kind, {}))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(head.rstrip() + "\n\n## Requirements\n\n" + "\n".join(blocks.values()))


def archive(ws, folder, today=None):
    """Merge a finished change's spec deltas into openspec/specs and move it to changes/archive."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    specs = Path(ws) / "openspec" / "specs"
    for delta in sorted((folder / "specs").glob("*/spec.md")):
        merge_spec(specs / delta.parent.name / "spec.md", delta.read_text(errors="replace"), delta.parent.name)
    stamp = (today or datetime.date.today()).isoformat()
    dest = changes_dir(ws) / "archive" / ("%s-%s" % (stamp, folder.name))
    n = 2
    while dest.exists():
        dest = changes_dir(ws) / "archive" / ("%s-%s-%d" % (stamp, folder.name, n))
        n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(dest))
    return dest


def archive_finished(ws, state, today=None):
    """Archive the run's change and every delta with no workable task left. Called only after an approving review,
    which has judged any BLOCKED task, so those are accepted. Deltas with unticked work stay open."""
    done = []
    for folder in [change_dir(ws, state)] + [Path(d["path"]) for d in open_deltas(ws, state)]:
        if folder.is_dir() and not open_tasks(folder):
            done.append(archive(ws, folder, today))
    return [str(p) for p in done if p]
