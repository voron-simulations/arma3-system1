import pytest

from finetune.handset import (
    CASES,
    COVER_CASES,
    NEW_CASES,
    NEW_PAIRS,
    PAIRS,
    HandCase,
    _s,
)
from finetune.oracle import assess
from finetune.question import LEGACY, SHIPPED
from finetune.scenario import EnemyKind, Waypoint

BY_ID = {c.id: c for c in CASES}

# Hand labels the oracle answers differently with every shipped option offered (None: no offered option's condition
# holds). Kept, not hidden: each is a place where judgment and the written doctrine part ways. See
# docs/guides/fine-tuning.md.
ORACLE_DISAGREES = {
    "a4": None,  # 1 aircraft 500 m off: rifles can't fight it, so keep moving; the oracle sees a comparable threat
    "x2": None,  # 1 tank 300 m behind: the task leads away from it; the oracle sees a comparable threat
}
# The same with only the legacy options offered: the cover cases' fallbacks.
ORACLE_DISAGREES_LEGACY = {
    **ORACLE_DISAGREES,
    # 1 aircraft 500 m off, as a4.
    "cv6": None,
    # 1 tank 300 m ahead of 7 men with no cover: judged a retreat; the tank is not twice the group, so the oracle
    # goes round it.
    "cv13": "flank",
}


def test_ids_unique():
    assert len(BY_ID) == len(CASES)


def test_pairs_refer_to_cases_and_differ():
    for p in PAIRS:
        assert BY_ID[p.a].label != BY_ID[p.b].label, p


def test_new_cases_cover_what_ablation_does_not():
    kinds = {c.kind for case in NEW_CASES for c in case.scenario.contacts}
    assert kinds == set(EnemyKind)
    tasks = {
        case.scenario.task.waypoint if case.scenario.task else None
        for case in NEW_CASES
    }
    assert None in tasks and len(tasks - {Waypoint.MOVE, Waypoint.SAD, None}) >= 4
    sizes = {case.scenario.group.size for case in NEW_CASES}
    assert {1, 2, 3, 12} <= sizes
    assert {c.label for c in NEW_CASES + COVER_CASES} == set(SHIPPED.names)
    assert len(NEW_CASES) >= 40 and len(NEW_PAIRS) >= 6


def test_cover_cases_include_the_minimal_pairs_asked_for():
    cover_pairs = {p.fact for p in NEW_PAIRS if "cover" in p.fact}
    # With and without cover; cover past the enemy; a broken group with cover; cover too far.
    assert {
        "cover",
        "cover past the enemy",
        "casualties with cover",
        "cover distance",
    } <= cover_pairs
    assert {c.kind.value for case in COVER_CASES for c in case.scenario.cover} == {
        "building",
        "forest",
    }


def test_oracle_disagreements_are_the_listed_ones():
    disagree = {
        c.id: assess(c.scenario).label
        for c in CASES
        if assess(c.scenario).label != c.label
    }
    assert disagree == ORACLE_DISAGREES


def test_legacy_oracle_disagreements_are_the_listed_ones():
    disagree = {
        c.id: assess(c.scenario, LEGACY).label
        for c in CASES
        if assess(c.scenario, LEGACY).label != c.label_for(LEGACY)
    }
    assert disagree == ORACLE_DISAGREES_LEGACY


def test_label_for_an_option_set():
    cover = next(c for c in COVER_CASES if c.label == "cover")
    assert cover.label_for(SHIPPED) == "cover"
    assert cover.label_for(LEGACY) == cover.fallback
    plain = BY_ID["d1"]
    assert plain.label_for(LEGACY) == plain.label_for(SHIPPED) == "flank"


@pytest.mark.parametrize(
    "label,fallback",
    [("smoke", None), ("cover", None), ("flank", "retreat"), ("cover", "cover")],
)
def test_invalid_hand_cases_are_rejected(label, fallback):
    with pytest.raises(ValueError):
        HandCase("x", label, "", _s(None, (1, 0, 0, 0)), fallback)
