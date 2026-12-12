from finetune.handset import CASES, NEW_CASES, NEW_PAIRS, PAIRS
from finetune.oracle import assess
from finetune.scenario import EnemyKind, Label, Waypoint

BY_ID = {c.id: c for c in CASES}

# Hand labels the oracle answers differently (None: no option's condition holds). Kept, not hidden: each is a place
# where judgment and the written doctrine part ways. See docs/guides/fine-tuning.md.
ORACLE_DISAGREES = {
    "a4": None,  # 1 aircraft 500 m off: rifles can't fight it, so keep moving; the oracle sees a comparable threat
    "x2": None,  # 1 tank 300 m behind: the task leads away from it; the oracle sees a comparable threat
}


def test_ids_unique():
    assert len(BY_ID) == len(CASES)


def test_pairs_refer_to_cases_and_differ():
    for p in PAIRS:
        assert BY_ID[p.a].label is not BY_ID[p.b].label, p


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
    assert {c.label for c in NEW_CASES} == set(Label)
    assert len(NEW_CASES) >= 40 and len(NEW_PAIRS) >= 6


def test_oracle_disagreements_are_the_listed_ones():
    disagree = {
        c.id: assess(c.scenario).label
        for c in CASES
        if assess(c.scenario).label is not c.label
    }
    assert disagree == ORACLE_DISAGREES
