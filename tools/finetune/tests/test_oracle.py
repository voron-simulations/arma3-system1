import dataclasses

import pytest

import ablation
from finetune import oracle
from finetune.handset import ABLATION_CASES, ABLATION_PAIRS
from finetune.oracle import (
    DOCTRINE,
    MARGIN_MAX,
    Doctrine,
    Reason,
    assess,
    decide,
    is_ahead,
)
from finetune.scenario import (
    Compass,
    Contact,
    EnemyKind,
    Group,
    Label,
    Scenario,
    Task,
    Waypoint,
    from_ablation,
)

BY_ID = {c.id: c for c in ABLATION_CASES}
NORTH_MOVE = Task(Waypoint.MOVE, 600, Compass.NORTH)


@pytest.mark.parametrize("case", ABLATION_CASES, ids=lambda c: c.id)
def test_agrees_with_ablation_hand_labels(case):
    assert assess(case.scenario).label is case.label


@pytest.mark.parametrize("pair", ABLATION_PAIRS, ids=lambda p: p.fact)
def test_ablation_pairs_flip(pair):
    a, b = assess(BY_ID[pair.a].scenario), assess(BY_ID[pair.b].scenario)
    assert (a.label, b.label) == (BY_ID[pair.a].label, BY_ID[pair.b].label)
    assert a.label is not b.label


def test_ablation_cases_cover_their_scenarios():
    assert [c.id for c in ABLATION_CASES] == [s[0] for s in ablation.SCENARIOS]


def _soldiers(n, distance, direction=Compass.NORTH):
    return Contact(n, EnemyKind.SOLDIER, distance, direction)


@pytest.mark.parametrize(
    "scenario,reason",
    [
        (Scenario(NORTH_MOVE, Group(1, 0, 2, 5)), Reason.BROKEN),
        (Scenario(NORTH_MOVE, Group(0, 8)), Reason.BROKEN),
        (
            Scenario(
                NORTH_MOVE, Group(8), (Contact(2, EnemyKind.TANK, 900, Compass.EAST),)
            ),
            Reason.OUTGUNNED,
        ),
        (
            Scenario(
                NORTH_MOVE,
                Group(8),
                (Contact(1, EnemyKind.STATIC_WEAPON, 400, Compass.NORTH),),
            ),
            Reason.STATIC_AHEAD,
        ),
        (Scenario(NORTH_MOVE, Group(8), (_soldiers(3, 300),)), Reason.BLOCKED),
        (Scenario(NORTH_MOVE, Group(8), (_soldiers(1, 300),)), Reason.CLEAR),
        (
            Scenario(
                NORTH_MOVE, Group(8), (Contact(1, EnemyKind.TANK, 300, Compass.SOUTH),)
            ),
            Reason.NO_OPTION,
        ),
        (Scenario(None, Group(8), (_soldiers(3, 150),)), Reason.CLEAR),
        (Scenario(NORTH_MOVE, Group(8), ()), Reason.CLEAR),
    ],
)
def test_rules(scenario, reason):
    assert decide(scenario) is reason


def test_attack_tasks_only_blocked_by_comparable_force():
    sad = Task(Waypoint.SAD, 300, Compass.NORTH)
    move = Task(Waypoint.MOVE, 300, Compass.NORTH)
    weak = (_soldiers(2, 300),)
    assert decide(Scenario(sad, Group(8), weak)) is Reason.CLEAR
    assert decide(Scenario(move, Group(8), weak)) is Reason.BLOCKED
    assert (
        decide(
            Scenario(
                dataclasses.replace(sad, waypoint=Waypoint.DESTROY),
                Group(8),
                (_soldiers(4, 300),),
            )
        )
        is Reason.BLOCKED
    )


def test_aircraft_never_block():
    s = Scenario(
        NORTH_MOVE, Group(12), (Contact(1, EnemyKind.AIRCRAFT, 200, Compass.NORTH),)
    )
    assert decide(s) is Reason.CLEAR


@pytest.mark.parametrize(
    "contact,ahead",
    [
        (_soldiers(1, 300), True),
        (_soldiers(1, 300, Compass.NORTHEAST), False),  # 212 m off the line
        (_soldiers(1, 150, Compass.NORTHEAST), True),  # 106 m off the line
        (_soldiers(1, 300, Compass.EAST), False),
        (_soldiers(1, 100, Compass.SOUTH), False),
        (_soldiers(1, 550), False),  # beyond block range
        (_soldiers(1, 0), True),
    ],
)
def test_ahead_geometry(contact, ahead):
    assert is_ahead(contact, NORTH_MOVE, DOCTRINE) is ahead


def test_beyond_the_objective_is_not_ahead():
    task = Task(Waypoint.MOVE, 200, Compass.NORTH)
    assert is_ahead(_soldiers(1, 300), task, DOCTRINE)
    assert not is_ahead(_soldiers(1, 350), task, DOCTRINE)


@pytest.mark.parametrize("distance", [0, 50])
@pytest.mark.parametrize("task_direction", [Compass.NORTH, Compass.SOUTHWEST])
def test_on_objective_direction_is_ignored(distance, task_direction):
    task = Task(Waypoint.HOLD, distance, task_direction)
    # On its waypoint the group has no route: a contact is on the objective if it is close, whatever its bearing.
    for direction in Compass:
        assert is_ahead(_soldiers(1, 100, direction), task, DOCTRINE)
        assert not is_ahead(_soldiers(1, 200, direction), task, DOCTRINE)


@pytest.mark.parametrize("waypoint", [Waypoint.HOLD, Waypoint.MOVE, Waypoint.SAD])
def test_on_objective_only_a_comparable_force_blocks(waypoint):
    task = Task(waypoint, 0, Compass.NORTH)
    assert (
        decide(Scenario(task, Group(8), (_soldiers(2, 100, Compass.SOUTH),)))
        is Reason.CLEAR
    )
    assert (
        decide(Scenario(task, Group(8), (_soldiers(4, 100, Compass.EAST),)))
        is Reason.BLOCKED
    )
    static = Contact(1, EnemyKind.STATIC_WEAPON, 50, Compass.WEST)
    assert decide(Scenario(task, Group(8), (static,))) is Reason.STATIC_AHEAD
    assert (
        decide(Scenario(task, Group(8), (_soldiers(4, 300, Compass.NORTH),)))
        is Reason.CLEAR
    )


def test_on_objective_labels_have_margin():
    # The on-objective cut is the rounding step, not a doctrine threshold, so it does not shrink margins.
    v = assess(
        Scenario(
            Task(Waypoint.GUARD, 50, Compass.EAST),
            Group(8),
            (_soldiers(1, 300, Compass.EAST),),
        )
    )
    assert v.label is Label.CONTINUE and v.margin >= 0.15


def test_margin_small_near_a_boundary():
    # 4 fit of 8 is exactly half the combat power: the broken rule is on its threshold.
    near = assess(Scenario(NORTH_MOVE, Group(4, 4)))
    assert near.margin <= 0.05
    far = assess(Scenario(NORTH_MOVE, Group(8)))
    assert far.label is Label.CONTINUE and far.margin == MARGIN_MAX


def test_no_option_has_no_label_and_no_margin():
    v = assess(
        Scenario(
            NORTH_MOVE, Group(8), (Contact(1, EnemyKind.TANK, 300, Compass.SOUTH),)
        )
    )
    assert v == oracle.Verdict(None, Reason.NO_OPTION, 0.0)


def test_margin_reflects_perturbation():
    # 3 soldiers 450 m ahead: block range 500 moving 10 % down to 450 still blocks, 15 % does not.
    v = assess(Scenario(NORTH_MOVE, Group(8), (_soldiers(3, 450),)))
    assert v.label is Label.FLANK and v.margin == 0.15


def test_doctrine_fields_are_positive_floats():
    for f in dataclasses.fields(Doctrine):
        value = getattr(DOCTRINE, f.name)
        assert isinstance(value, float) and value > 0, f.name
    for kind in EnemyKind:
        assert DOCTRINE.weight(kind) > 0 and DOCTRINE.reach(kind) > 0


def test_from_ablation_kinds():
    s = from_ablation(
        ("SAD", 300, "north"),
        (8, 0, 0, 0),
        [(1, "static", 250, "north"), (1, "armor", 900, "west")],
    )
    assert [c.kind for c in s.contacts] == [EnemyKind.STATIC_WEAPON, EnemyKind.TANK]
