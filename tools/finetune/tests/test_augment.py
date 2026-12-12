import random
from collections import Counter

import pytest

from finetune import metrics
from finetune.augment import Asked, Augment, ask
from finetune.question import LEGACY, SHIPPED, Descriptions, OptionSet, subsets


def _labels(label_of):
    """Per-set labels from a function of the set, as Example.labels holds them."""
    return {o: label_of(o) for o in subsets(SHIPPED)}


# An outgunned group with cover close by: cover when offered, else retreat; nothing applies without either.
COVER_STATE = _labels(
    lambda o: (
        "cover" if "cover" in o.names else "retreat" if "retreat" in o.names else None
    )
)


def _many(labels, aug, n=4000, seed=0):
    rng = random.Random(seed)
    return [ask(rng, labels, aug) for _ in range(n)]


def test_full_set_share_and_subsets():
    asked = _many(COVER_STATE, Augment())
    full = sum(a.options == SHIPPED for a in asked) / len(asked)
    assert 0.45 <= full <= 0.55
    sizes = Counter(len(a.options.names) for a in asked)
    assert set(sizes) == {2, 3, 4}
    # The label is recomputed for the set offered.
    for a in asked:
        assert a.label == COVER_STATE[a.options]


def test_only_labelled_sets_are_offered():
    asked = _many(COVER_STATE, Augment(), n=500)
    assert all(COVER_STATE[a.options] is not None for a in asked)


def test_order_and_descriptions_vary():
    asked = _many(COVER_STATE, Augment(full_set_share=1.0), n=2000)
    assert len({a.order for a in asked}) == 24
    bare = sum(a.descriptions is Descriptions.BARE for a in asked) / len(asked)
    assert 0.2 <= bare <= 0.3


def test_hold_out_never_offers_the_option():
    aug = Augment(hold_out=("cover",))
    assert aug.full == LEGACY
    asked = _many(COVER_STATE, aug, n=2000)
    assert not any("cover" in a.options.names for a in asked)
    assert {a.label for a in asked} == {"retreat"}


def test_nothing_to_ask_without_a_label():
    assert ask(random.Random(0), _labels(lambda o: None), Augment()) is None
    only_cover = _labels(lambda o: "cover" if "cover" in o.names else None)
    assert ask(random.Random(0), only_cover, Augment(hold_out=("cover",))) is None


def test_smaller_set_when_the_full_one_has_no_label():
    no_full = {**COVER_STATE, SHIPPED: None}
    asked = _many(no_full, Augment(), n=300)
    assert all(a.options != SHIPPED for a in asked)


def test_deterministic_for_a_seed():
    assert _many(COVER_STATE, Augment(), 50, 3) == _many(COVER_STATE, Augment(), 50, 3)


@pytest.mark.parametrize(
    "bad",
    [
        dict(full_set_share=1.5),
        dict(bare_share=-0.1),
        dict(hold_out=("smoke",)),
        dict(hold_out=("cover", "flank", "retreat")),
    ],
)
def test_invalid_augment_is_rejected(bad):
    with pytest.raises(ValueError):
        Augment(**bad)


@pytest.mark.parametrize(
    "kw",
    [dict(order=(0, 0, 1)), dict(label="cover")],
)
def test_invalid_asked_is_rejected(kw):
    with pytest.raises(ValueError):
        Asked(
            **{
                **dict(
                    options=LEGACY,
                    order=(0, 1, 2),
                    descriptions=Descriptions.SHIPPED,
                    label="flank",
                ),
                **kw,
            }
        )


def test_compare_marks_options_a_set_lacks():
    a = metrics.score([], [], LEGACY.names)
    b = metrics.score([], [], SHIPPED.names)
    text = metrics.compare_markdown({"x": {"sets": {"s": a}}, "y": {"sets": {"s": b}}})
    assert "| cover | - | 0/0 |" in text
    assert OptionSet.of("cover", "flank").key == "cover,flank"
