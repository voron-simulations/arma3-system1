"""What SQF sends the decision model, mirrored in Python: the state text and the question.

The state text reimplements addons/decision/fnc_collectContext.sqf and must change with it
(docs/reference/context-format.md). The question, the compass points and the cover radius are read from
addons/decision/script_component.hpp, so they never drift. Standard library only: tools/ablation.py imports this
as a `uv run` script without dependencies.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTION = ROOT / "addons" / "decision" / "script_component.hpp"


def _defines():
    # SQF macros continue over lines ending in a backslash.
    return re.sub(r"\\\r?\n", " ", QUESTION.read_text(encoding="utf-8"))


def sqf_question():
    """DECISION_INSTRUCTIONS and DECISION_OPTIONS as SQF defines them."""
    text = _defines()
    instructions = re.search(r'#define DECISION_INSTRUCTIONS "(.*)"', text).group(1)
    options_line = re.search(r"#define DECISION_OPTIONS (.*)", text).group(1)
    options = dict(re.findall(r'\["(\w+)",\s*"([^"]*)"\]', options_line))
    return instructions, options


def sqf_define(name):
    """The text of an SQF define in script_component.hpp, e.g. `200` for COVER_RADIUS."""
    return re.search(rf"#define {name} (.*)", _defines()).group(1).strip()


def sqf_compass_points():
    """COMPASS_POINTS as SQF defines them, clockwise from north."""
    return tuple(
        re.findall(
            r'"(\w+)"', re.search(r"#define COMPASS_POINTS (.*)", _defines()).group(1)
        )
    )


COMPASS_POINTS = sqf_compass_points()
# fnc_findCover lists cover only this close, so farther cover never reaches the text.
COVER_RADIUS = int(sqf_define("COVER_RADIUS"))
# fnc_findCover's kinds, in the order it lists them.
COVER_KINDS = ("building", "forest")

# fnc_collectContext's enemy kinds, singular and plural, in the order its isKindOf checks run.
KIND_NOUNS = {
    "soldier": ("soldier", "soldiers"),
    "tank": ("tank", "tanks"),
    "aircraft": ("aircraft", "aircraft"),
    "static weapon": ("static weapon", "static weapons"),
    "vehicle": ("vehicle", "vehicles"),
    "other contact": ("other contact", "other contacts"),
}
STATUSES = ("fit", "out of ammunition", "injured", "dead or incapacitated")


def task_sentence(waypoint_type, distance=0, direction=""):
    """The `Task:` sentence; `waypoint_type` None is a group without a current waypoint."""
    if waypoint_type is None:
        return "Task: none."
    action = {"MOVE": "move to", "SAD": "search and destroy at"}.get(
        waypoint_type, waypoint_type.lower() + " at"
    )
    return f"Task: {action} a point {distance} m to the {direction}."


def group_sentence(fit, no_ammo, injured, down):
    size = fit + no_ammo + injured + down
    counts = ", ".join(
        f"{n} {status}" for n, status in zip((fit, no_ammo, injured, down), STATUSES)
    )
    return f"Group of {size} {'man' if size == 1 else 'men'}: {counts}."


def contact_key(distance, kind, direction):
    """fnc_collectContext sorts its bucket keys [distance, singular, plural, compass]; this orders contacts alike."""
    return (distance, *KIND_NOUNS[kind], direction)


def contact_phrase(count, kind, distance, direction):
    return f"{count} {KIND_NOUNS[kind][count != 1]} {distance} m to the {direction}"


def contacts_sentence(contacts):
    """The `Known enemies:` sentence from (count, kind, distance, direction) buckets, in any order."""
    if not contacts:
        return "Known enemies: none."
    ordered = sorted(contacts, key=lambda c: contact_key(c[2], c[1], c[3]))
    return "Known enemies: " + "; ".join(contact_phrase(*c) for c in ordered) + "."


def cover_sentence(cover):
    """The `Cover:` sentence from (kind, distance, direction) entries, at most one per kind, in any order."""
    if not cover:
        return "Cover: none nearby."
    ordered = sorted(cover, key=lambda c: COVER_KINDS.index(c[0]))
    return "Cover: " + "; ".join(f"{k} {d} m to the {b}" for k, d, b in ordered) + "."


def state_text(task, group, contacts, cover):
    """The whole state: `task` is (waypoint type, distance, direction) or None, `group` the four status counts,
    `contacts` the enemy buckets and `cover` what fnc_findCover found."""
    return " ".join(
        [
            task_sentence(*task) if task else task_sentence(None),
            group_sentence(*group),
            contacts_sentence(contacts),
            cover_sentence(cover),
        ]
    )
