"""Choose a task's track from a scored rubric, so each decision is explainable and tunable.

The small router model scores the request on six dimensions (0-2 each). The total picks the track:
fast (one agent, no plan), medium (OpenSpec plan, build, one review) or full (goal, plan review, review loops).
"""
import re

DIMENSIONS = {
    "screens": "screens or views: 1 = 0, 2-3 = 1, 4+ = 2",
    "features": "distinct features or mechanics: 1-3 = 0, 4-6 = 1, 7+ = 2",
    "footprint": "code: a small edit or a new single-file thing = 0, changes across several modules = 1, "
                 "a new multi-module project = 2",
    "choices": "open choices: concrete spec = 0, some taste or design choices = 1, open-ended = 2",
    "external": "external pieces: none = 0, one API or library = 1, backend, auth, payments or sync = 2",
    "checkability": "checking it: obvious pass/fail = 0, needs manual play or looking = 1, hard to judge = 2",
}
TRACKS = ("fast", "medium", "full")
SIZE = {"fast": "trivial", "medium": "medium", "full": "standard"}   # the phase engine's names
FAST_MAX, MEDIUM_MAX = 3, 4    # calibrated: a new 3-screen app scores 5, a module refactor 4, a small game 2
QUICK = re.compile(r"\b(?:quick(?:ly)?|one[- ]shot)\b", re.I)


def valid_scores(scores):
    """Scores for every dimension, each 0, 1 or 2; otherwise None."""
    if not isinstance(scores, dict):
        return None
    out = {}
    for key in DIMENSIONS:
        value = scores.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value not in (0, 1, 2):
            return None
        out[key] = value
    return out


def decide(scores, task="", research=False, risky=False, override=None, fast_max=FAST_MAX, medium_max=MEDIUM_MAX):
    """(track, reason). An explicit override wins; research is always full; risky work is at least medium."""
    if override in TRACKS:
        return override, "You chose the %s track" % override
    if research:
        return "full", "Research always uses the full track"
    total = sum(scores.values())
    track = "fast" if total <= fast_max else "medium" if total <= medium_max else "full"
    reason = "Score %d of %d (%s)" % (total, 2 * len(DIMENSIONS), scorecard(scores))
    if QUICK.search(task or "") and not risky:
        return "fast", reason + "; you asked for it quickly"
    if risky and track == "fast":
        return "medium", reason + "; auth, payments or data migration needs at least a planned review"
    return track, reason


def scorecard(scores):
    return ", ".join("%s %d" % (key, scores[key]) for key in DIMENSIONS)


def prompt():
    lines = "\n".join("- %s: %s" % (key, rule) for key, rule in DIMENSIONS.items())
    return ("Score the request on each dimension with 0, 1 or 2:\n" + lines +
            "\nAlso set research (true when it needs a literature or market search) and risky (true when it touches "
            "authentication, payments or data migration).")
