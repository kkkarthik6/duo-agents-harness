"""Stop a revise loop that cannot end: the reviewer keeps raising the same defect, and the builder cannot fix it
(for example a bug in a file outside the project). Counts and numbers change every round, so they are ignored."""
import re

LOOP_AFTER = 3          # this many REVISE reviews in a row that say the same thing
SAME = 0.75             # word overlap that counts as "the same"


def required_fixes(text):
    section = re.search(r"(?im)^(?:#{1,6}[ \t]+|\*\*)required fix(?:es)?[ \t]*:?(?:\*\*)?[ \t]*$\n"
                        r"([\s\S]*?)(?=^#{1,6}\s|^\*\*(?:next|blocked|stage remaining):?\*\*|\Z)", str(text))
    return section[1].strip() if section else ""


def fingerprint(text):
    text = required_fixes(text) or text
    words = re.findall(r"[a-z_]{3,}", re.sub(r"\d+", " ", str(text).lower()))
    locations = re.findall(r"`([^`\n]+)`[ \t]+(?:line|row)[ \t]+(\d+)\b", str(text), re.I)
    return sorted(set(words) | {"location:%s:%s" % loc for loc in locations})


def same_finding(a, b):
    a, b = set(a), set(b)
    locations_a = {word for word in a if word.startswith("location:")}
    locations_b = {word for word in b if word.startswith("location:")}
    if locations_a and locations_b and locations_a.isdisjoint(locations_b):
        return False
    return bool(a and b) and len(a & b) / len(a | b) >= SAME


def looping(prints):
    last = list(prints)[-LOOP_AFTER:]
    return len(last) == LOOP_AFTER and all(same_finding(last[0], p) for p in last[1:])


def reset_after_stop(state):
    """Start a new review window after a repeat-defect stop. Keep review entries and build limits."""
    if state.pop("repeat_defect", False):
        state.pop("loop_reason", None)
        state.pop("stop_reason", None)
        state.update(review_prints=[], review_run=0)


def independent_next(state):
    """Recover once when the reviewer explicitly identifies unblocked builder work."""
    if state.get("review_recovery_used") or state.get("sec_blocked") or state.get("blocker"):
        return ""
    review = next((e for e in reversed(state.get("entries", [])) if e.get("kind") == "critique"), {})
    if review.get("verdict") != "REVISE" or review.get("outcome") != "progress":
        return ""
    text = review.get("prose", "")
    match = re.search(r"(?im)^(?:\*\*)?Next(?:\*\*)?:(?:\*\*)?[ \t]*(.+)$", text)
    if not match:
        return ""
    action = match[1].strip()
    if (re.search(r"\bbuilder\s+(?:(?:can|should|will|may)\s+)?(?:apply|applies|implement|fix|run|check|verify|finish|continue|complete|start|write|update)\w*\b", action, re.I) and
            re.search(r"\b(?:offline|independently|without (?:waiting|approval|network access))\b", action, re.I)):
        return action
    return ""
