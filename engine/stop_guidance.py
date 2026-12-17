"""Turn a blocked agent turn into a message the person can act on: what stopped, whether it needs them, and numbered steps."""
import re

from . import harness

MAX_CAUSE = 360
MAX_ITEMS = 3
INSTALL_TERMS = ("node_modules", "npm install", "not installed", "no packages", "packages are not installed",
                 "dependencies are not installed", "modulenotfounderror", "command not found")
REVISE = re.compile(r"(?m)^\W*(REVISE|NEEDS[ _-]?WORK)\b", re.I)


def _clip(text, limit=MAX_CAUSE):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def blocked_reason(detail):
    for match in re.finditer(r"(?im)^\s*blocked[ \t]*:[ \t]*([^\n]*)", detail or ""):
        reason = match[1].strip()
        if re.fullmatch(r"(?:none(?: established| identified| currently)?|no blockers?|n/a)[.!]?"
                        r"(?:\s+If\b[^\n]*)?", reason, re.I):
            continue
        return _clip(reason) or "Unspecified blocker"
    return ""


def _cause(detail, notes):
    """The reviewer's own reason, in a few short lines: its unmet outcomes first, otherwise its first prose paragraph."""
    reason = blocked_reason(detail)
    if reason:
        return [reason]
    items = [name + ": " + _clip(value, 160) for name, value in list((notes or {}).get("review_outcomes", {}).items())[:MAX_ITEMS]]
    if items:
        return items
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", str(detail or "")) if p.strip() and not p.strip().startswith("#")]
    paragraphs = [p for p in paragraphs if not REVISE.match(p) or len(p.split()) > 3]
    return [_clip(paragraphs[0])] if paragraphs else []


def explain(kind, outcome, blocker, detail, notes=None):
    """Return {rule, why, next, steps, needs_you}. Never raises; an unknown case still gets plain steps."""
    text = str(detail or "")
    low = text.lower()
    causes = _cause(text, notes)

    resume = "Press Resume."
    if outcome == "needs_human":
        rule, needs_you = "Duo needs an answer from you", True
        steps = ["Open the question Duo asked, in the run chat or the Questions list, and answer it.", resume]
        headline = "An agent asked you a question and cannot go on without your answer."
    elif "registry.npmjs.org" in low and any(term in low for term in ("dns", "enotfound", "eai_again")):
        rule, needs_you = "Package installation needs network access", True
        headline = "The worker could not find the network address for registry.npmjs.org. Package installation failed."
        steps = ["Allow the build agent to reach registry.npmjs.org, or give it the location of an available package cache. The agent runs npm install.",
                 "If access is available, select Continue so the builder can retry and report the result."]
        causes = []
    elif (kind == "critique" and (REVISE.search(text) or "required fixes" in low)
          and blocker in (None, "no_outcome", "data_missing") and not blocked_reason(text)
          and not any(t in low for t in INSTALL_TERMS)):
        rule, needs_you = "Reviewer asked for changes", False
        headline = "The reviewer read the work and wants it changed. Nothing is missing from you."
        steps = ["Press Resume. Duo sends the reviewer's required fixes back to the builder.",
                 "To change direction instead, say so in the run chat before you resume."]
    elif any(t in low for t in INSTALL_TERMS) or blocker == "tool_missing":
        rule, needs_you = "Packages or tools are not installed", False
        headline = "The agent could not check the work because dependencies or a tool are not installed."
        steps = ["The build agent should install the project dependencies and retry the check.",
                 "Press Resume so the reviewer checks again."]
    elif blocker in harness.BLOCKERS and blocker not in ("no_outcome", "data_missing"):
        text_, step = harness.BLOCKERS[blocker]
        rule, needs_you, headline, steps = "Task blocked: " + blocker.replace("_", " "), True, text_, [step]
    elif blocker == "data_missing":
        rule, needs_you = "Task blocked: input is missing", True
        headline = "The agent says an input it needs is missing."
        steps = ["Read the reason below and put the missing file or fact in the project folder, or write it in the run chat.",
                 "If the reason is about something the agent could produce itself, tell it so in the run chat.", resume]
    else:
        rule, needs_you = "Task blocked", False
        headline = "The agent stopped without finishing and did not say what it needs."
        steps = ["Tell Duo what to do next in the run chat, or press Resume to let it try again."]
    reasons = " ".join(("(%d) %s" % (i + 1, c)) for i, c in enumerate(causes)) if len(causes) > 1 else (causes[0] if causes else "")
    why = " ".join(part for part in (headline, ("Reason: " + reasons) if reasons else "") if part)
    return {"rule": rule, "why": why, "next": steps[0], "steps": steps, "needs_you": needs_you}

def ask_for_action(run_dir, task_id, guide):
    from . import broker
    question = guide["why"] + "\n\n" + guide["steps"][0] + "\n\nWhat access or input is available?"
    # Update the earlier install-by-hand question in place so saved runs show one request.
    for row in broker.questions(run_dir):
        if row["node"] == task_id and row["status"] == "open" and row.get("recommendation_actor") == "Duo":
            if row["text"] == question:
                return row
            if (guide["rule"] == "Package installation needs network access" and
                    row["text"].startswith(guide["why"]) and
                    row.get("recommendation", "").startswith("In the project folder, run npm install")):
                broker.question_context(run_dir, row["question_id"], text=question, recommendation=guide["steps"][0])
                return
    return broker.ask(run_dir, task_id, question,
                      recommendation=guide["steps"][0], recommendation_actor="Duo")
