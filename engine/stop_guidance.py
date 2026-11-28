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


def _cause(detail, notes):
    """The reviewer's own reason, in a few short lines: its unmet outcomes first, otherwise its first prose paragraph."""
    items = [name + ": " + _clip(value, 160) for name, value in list((notes or {}).get("review_outcomes", {}).items())[:MAX_ITEMS]]
    if items:
        return items
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", str(detail or "")) if p.strip() and not p.strip().startswith("#")]
    paragraphs = [p for p in paragraphs if not REVISE.match(p) or len(p.split()) > 3]
    return [_clip(paragraphs[0])] if paragraphs else []


def explain(kind, outcome, blocker, detail, notes=None, error_id=None):
    """Return {rule, why, next, steps, needs_you}. Never raises; an unknown case still gets plain steps."""
    text = str(detail or "")
    low = text.lower()
    causes = _cause(text, notes)
    reference = ("Full details: diagnostic " + error_id + ".") if error_id else ""
    resume = "Press Resume."
    if outcome == "needs_human":
        rule, needs_you = "Duo needs an answer from you", True
        steps = ["Open the question Duo asked, in the run chat or the Questions list, and answer it.", resume]
        headline = "An agent asked you a question and cannot go on without your answer."
    elif kind == "critique" and (REVISE.search(text) or "required fixes" in low) and not any(t in low for t in INSTALL_TERMS):
        rule, needs_you = "Reviewer asked for changes", False
        headline = "The reviewer read the work and wants it changed. Nothing is missing from you."
        steps = ["Press Resume. Duo sends the reviewer's required fixes back to the builder.",
                 "To change direction instead, say so in the run chat before you resume."]
    elif any(t in low for t in INSTALL_TERMS) or blocker == "tool_missing":
        rule, needs_you = "Packages or tools are not installed", True
        headline = "The agent could not check the work because dependencies or a tool are not installed."
        steps = ["Install them in the project folder, for example run npm install there, or tell Duo in the run chat: Install the dependencies, then continue.",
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
    why = " ".join(part for part in (headline, ("Reason: " + reasons) if reasons else "", reference) if part)
    return {"rule": rule, "why": why, "next": steps[0], "steps": steps, "needs_you": needs_you}
