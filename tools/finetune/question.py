"""The SQF question as the decision service receives it: option sets, description variants and option-order
bookkeeping for training and evaluation."""

from __future__ import annotations

import enum
import itertools
from dataclasses import dataclass

import sqf_mirror

INSTRUCTIONS, OPTIONS = sqf_mirror.sqf_question()
QUESTION_ID = "choice"


class Descriptions(enum.Enum):
    """How option descriptions are worded in a question."""

    # As DECISION_OPTIONS has them: what the option does, then after a colon when it applies.
    SHIPPED = "shipped"
    # What the option does only, as tools/ablation.py's "bare descriptions": the model must judge when from the name
    # of the action, so it can't lean on a matching phrase alone.
    BARE = "bare"


def description(name: str, variant: Descriptions = Descriptions.SHIPPED) -> str:
    text = OPTIONS[name]
    return text.split(":")[0] if variant is Descriptions.BARE else text


@dataclass(frozen=True, order=True)
class OptionSet:
    """Options offered together, in service order: the extension's client (jev) sends criteria as a BTreeMap, so the
    service sees them by name. Only DECISION_OPTIONS can be offered: the others have no description.
    """

    names: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(self.names) < 2:
            raise ValueError(
                f"the extension refuses fewer than 2 options, got {self.names}"
            )
        if tuple(sorted(set(self.names))) != self.names:
            raise ValueError(
                f"option names must be unique and in name order, got {self.names}"
            )
        unknown = set(self.names) - set(OPTIONS)
        if unknown:
            raise ValueError(f"not in DECISION_OPTIONS: {sorted(unknown)}")

    @staticmethod
    def of(*names: str) -> OptionSet:
        return OptionSet(tuple(sorted(names)))

    @property
    def key(self) -> str:
        """A stable text form, for JSON keys and report titles."""
        return ",".join(self.names)

    @staticmethod
    def from_key(key: str) -> OptionSet:
        return OptionSet(tuple(key.split(",")))

    def without(self, names: tuple[str, ...] | frozenset[str]) -> OptionSet:
        return OptionSet(tuple(n for n in self.names if n not in names))

    def index(self, name: str) -> int:
        """The option's position in service order."""
        return self.names.index(name)


SHIPPED = OptionSet.of(*OPTIONS)
# The options before cover: evaluated so that adding an option can't silently break the old choice.
LEGACY = OptionSet.of("continue", "flank", "retreat")


def subsets(base: OptionSet = SHIPPED) -> tuple[OptionSet, ...]:
    """Every set of at least 2 of `base`'s options, smallest first."""
    return tuple(
        OptionSet(combo)
        for size in range(2, len(base.names) + 1)
        for combo in itertools.combinations(base.names, size)
    )


def criteria(
    options: OptionSet = SHIPPED,
    variant: Descriptions = Descriptions.SHIPPED,
    reverse: bool = False,
) -> dict[str, str]:
    return {
        name: description(name, variant)
        for name in sorted(options.names, reverse=reverse)
    }


def service_questions(
    options: OptionSet = SHIPPED,
    reverse: bool = False,
    variant: Descriptions = Descriptions.SHIPPED,
) -> dict:
    """The `questions` object of a decision request, as `Agent.predict` takes it."""
    return {
        QUESTION_ID: {
            "type": "choice",
            "instructions": INSTRUCTIONS,
            "criteria": criteria(options, variant, reverse),
        }
    }


def internal_question(
    options: OptionSet = SHIPPED, variant: Descriptions = Descriptions.SHIPPED
) -> dict:
    """What `Agent._to_internal` makes of the service question, for `build_sequence`."""
    return {"t": "choice", "ins": INSTRUCTIONS, "crit": criteria(options, variant)}


def marker_index(order: tuple[int, ...] | list[int], index: int) -> int:
    """Which marker the option at service position `index` gets when `build_sequence` lays options out in `order`."""
    return list(order).index(index)
