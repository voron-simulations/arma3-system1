import itertools

import pytest

import sqf_mirror
from finetune import question
from finetune.question import LEGACY, SHIPPED, Descriptions, OptionSet, subsets


def test_question_is_the_sqf_one():
    instructions, options = sqf_mirror.sqf_question()
    assert question.INSTRUCTIONS == instructions
    assert question.service_questions()["choice"]["criteria"] == {
        k: options[k] for k in sorted(options)
    }
    assert list(question.criteria(reverse=True)) == sorted(options, reverse=True)
    assert question.internal_question() == {
        "t": "choice",
        "ins": instructions,
        "crit": question.criteria(),
    }


def test_shipped_is_every_sqf_option_in_service_order():
    assert SHIPPED.names == tuple(sorted(sqf_mirror.sqf_question()[1]))
    assert LEGACY.names == ("continue", "flank", "retreat")
    assert SHIPPED.index("flank") == SHIPPED.names.index("flank")


def test_subset_criteria_and_bare_descriptions():
    crit = question.criteria(LEGACY, Descriptions.BARE)
    assert list(crit) == ["continue", "flank", "retreat"]
    # Cut at the colon, as tools/ablation.py's "bare descriptions".
    assert crit["retreat"] == "withdraw from the contacts"
    assert all(":" not in d for d in crit.values())
    assert question.service_questions(LEGACY, reverse=True)["choice"]["criteria"] == {
        k: question.OPTIONS[k] for k in ("retreat", "flank", "continue")
    }


def test_subsets_cover_every_set_of_two_or_more():
    sets = subsets(SHIPPED)
    n = len(SHIPPED.names)
    assert len(sets) == 2**n - 1 - n
    assert SHIPPED in sets and LEGACY in sets
    assert len(set(sets)) == len(sets)
    assert subsets(LEGACY) == (
        OptionSet.of("continue", "flank"),
        OptionSet.of("continue", "retreat"),
        OptionSet.of("flank", "retreat"),
        LEGACY,
    )


def test_key_round_trip_and_without():
    assert OptionSet.from_key(LEGACY.key) == LEGACY
    assert LEGACY.key == "continue,flank,retreat"
    assert SHIPPED.without(("cover",)) == LEGACY
    assert OptionSet.of("retreat", "continue") == OptionSet(("continue", "retreat"))


@pytest.mark.parametrize(
    "names",
    [
        ("continue",),
        ("flank", "continue"),
        ("continue", "continue"),
        ("continue", "smoke"),
    ],
)
def test_invalid_option_sets_are_rejected(names):
    with pytest.raises(ValueError):
        OptionSet(names)


@pytest.mark.parametrize("order", list(itertools.permutations(range(3))))
def test_marker_index_points_at_the_label(order):
    for label in LEGACY.names:
        idx = LEGACY.index(label)
        # The marker build_sequence emits at position j introduces option order[j].
        assert order[question.marker_index(order, idx)] == idx
