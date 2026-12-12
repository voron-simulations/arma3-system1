"""How each training example is asked: which options are offered, in what order, worded how. Pure, no torch.

Asked always with the same options in the same words, the model could learn which name goes with which situation and
never read a description; a varied set and wording make the description the thing to read, so an option added later
can work from its description.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from finetune.question import SHIPPED, Descriptions, OptionSet, subsets

# Most examples offer the full set, as the game does; the rest offer a random smaller one.
FULL_SET_SHARE = 0.5
# Examples whose descriptions are cut at the colon, so the condition after it is not there to match.
BARE_SHARE = 0.25


@dataclass(frozen=True)
class Augment:
    """`hold_out` options are never offered: training without them measures how well an option works from its
    description alone."""

    full_set_share: float = FULL_SET_SHARE
    bare_share: float = BARE_SHARE
    hold_out: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("full_set_share", "bare_share"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} is a share, in [0, 1]")
        unknown = set(self.hold_out) - set(SHIPPED.names)
        if unknown:
            raise ValueError(
                f"can only hold out shipped options, not {sorted(unknown)}"
            )
        if len(SHIPPED.names) - len(set(self.hold_out)) < 2:
            raise ValueError(
                "holding these out leaves fewer than 2 options to train on"
            )

    @property
    def full(self) -> OptionSet:
        """The largest set training offers; also the set validation asks with."""
        return SHIPPED.without(self.hold_out)

    @property
    def option_sets(self) -> tuple[OptionSet, ...]:
        return subsets(self.full)


@dataclass(frozen=True)
class Asked:
    """One way of asking an example: the options, their layout as indexes into service order, and the wording."""

    options: OptionSet
    order: tuple[int, ...]
    descriptions: Descriptions
    label: str

    def __post_init__(self) -> None:
        if sorted(self.order) != list(range(len(self.options.names))):
            raise ValueError(f"order {self.order} is not a permutation of the options")
        if self.label not in self.options.names:
            raise ValueError(f"{self.label!r} is not offered in {self.options.key}")


def ask(
    rng: random.Random, labels: dict[OptionSet, str | None], aug: Augment
) -> Asked | None:
    """How to ask an example with these per-set labels this epoch; None when no set training offers has a label."""
    labelled = [o for o in aug.option_sets if labels.get(o) is not None]
    if not labelled:
        return None
    smaller = [o for o in labelled if o != aug.full]
    full_ok = aug.full in labelled
    options = (
        aug.full
        if full_ok and (not smaller or rng.random() < aug.full_set_share)
        else rng.choice(smaller)
    )
    n = len(options.names)
    return Asked(
        options,
        # A fresh option order per example and epoch, so the model can't tie an answer to a position.
        tuple(rng.sample(range(n), n)),
        Descriptions.BARE if rng.random() < aug.bare_share else Descriptions.SHIPPED,
        labels[options],
    )
