"""The SQF question as the decision service receives it, and option-order bookkeeping for training."""

from __future__ import annotations

import sqf_mirror
from finetune.scenario import Label

INSTRUCTIONS, OPTIONS = sqf_mirror.sqf_question()
# The extension's client (jev) sends criteria as a BTreeMap, so the service sees the options in name order.
OPTION_NAMES = tuple(sorted(OPTIONS))
QUESTION_ID = "choice"


def criteria(reverse: bool = False) -> dict[str, str]:
    return {name: OPTIONS[name] for name in sorted(OPTION_NAMES, reverse=reverse)}


def service_questions(reverse: bool = False) -> dict:
    """The `questions` object of a decision request, as `Agent.predict` takes it."""
    return {
        QUESTION_ID: {
            "type": "choice",
            "instructions": INSTRUCTIONS,
            "criteria": criteria(reverse),
        }
    }


def internal_question() -> dict:
    """What `Agent._to_internal` makes of the service question, for `build_sequence`."""
    return {"t": "choice", "ins": INSTRUCTIONS, "crit": criteria()}


def label_index(label: Label) -> int:
    """The label's position among the options in service order."""
    return OPTION_NAMES.index(label.value)


def marker_index(order: tuple[int, ...] | list[int], index: int) -> int:
    """Which marker the option at service position `index` gets when `build_sequence` lays options out in `order`."""
    return list(order).index(index)
