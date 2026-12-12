import dataclasses
import json
from pathlib import Path

import pytest

import ablation
import sqf_mirror
from finetune import oracle
from finetune.handset import ABLATION_CASES, ABLATION_PAIRS, CASES
from finetune.oracle import (
    DOCTRINE,
    MARGIN_MAX,
    RULES,
    Doctrine,
    Reason,
    assess,
    assess_all,
    decide,
    is_ahead,
)
from finetune.question import LEGACY, SHIPPED, OptionSet, subsets
from finetune.scenario import (
    Compass,
    Contact,
    Cover,
    CoverKind,
    EnemyKind,
    Group,
    Scenario,
    Task,
    Waypoint,
    from_ablation,
)

LEGACY_ORACLE = json.loads(
    (Path(__file__).parent / "data" / "legacy_oracle.json").read_text()
)

BY_ID = {c.id: c for c in ABLATION_CASES}
NORTH_MOVE = Task(Waypoint.MOVE, 600, Compass.NORTH)


@pytest.mark.parametrize("case", ABLATION_CASES, ids=lambda c: c.id)
def test_agrees_with_ablation_hand_labels(case):
    assert assess(case.scenario).label == case.label


@pytest.mark.parametrize("pair", ABLATION_PAIRS, ids=lambda p: p.fact)
def test_ablation_pairs_flip(pair):
    a, b = assess(BY_ID[pair.a].scenario), assess(BY_ID[pair.b].scenario)
    assert (a.label, b.label) == (BY_ID[pair.a].label, BY_ID[pair.b].label)
    assert a.label != b.label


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
    assert v.label == "continue" and v.margin >= 0.15


def test_margin_small_near_a_boundary():
    # 4 fit of 8 is exactly half the combat power: the broken rule is on its threshold.
    near = assess(Scenario(NORTH_MOVE, Group(4, 4)))
    assert near.margin <= 0.05
    far = assess(Scenario(NORTH_MOVE, Group(8)))
    assert far.label == "continue" and far.margin == MARGIN_MAX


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
    assert v.label == "flank" and v.margin == 0.15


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


# ---- one rule per option, the label being the best offered


def test_rules_match_decision_options():
    # A shipped option without a rule could not be labelled; a rule for an option SQF lacks would label examples the
    # game never asks about, unless it is marked as not shipped yet.
    options = set(sqf_mirror.sqf_question()[1])
    assert {n for n, r in RULES.items() if r.shipped} == options
    assert not {n for n, r in RULES.items() if not r.shipped} & options
    assert len({r.rank for r in RULES.values()}) == len(RULES)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_legacy_options_reproduce_the_three_option_oracle_on_the_hand_set(case):
    if case.id not in LEGACY_ORACLE["hand"]:
        pytest.skip("added with cover, after the three-option oracle")
    v = assess(case.scenario, LEGACY)
    assert [v.label, v.reason.name, v.margin] == LEGACY_ORACLE["hand"][case.id]


def test_legacy_options_reproduce_the_three_option_oracle_on_sampled_states():
    for row in LEGACY_ORACLE["sampled"]:
        s = Scenario.from_json({**row["scenario"], "cover": []})
        v = assess(s, LEGACY)
        assert (v.label, v.reason.name, v.margin) == (
            row["label"],
            row["reason"],
            row["margin"],
        ), s.render()


def test_without_cover_the_shipped_set_answers_like_the_legacy_one():
    for row in LEGACY_ORACLE["sampled"][:200]:
        s = Scenario.from_json({**row["scenario"], "cover": []})
        assert assess(s).label == assess(s, LEGACY).label


OUTGUNNED = Scenario(
    NORTH_MOVE, Group(4), (Contact(10, EnemyKind.SOLDIER, 300, Compass.NORTH),)
)


def _with_cover(s, distance=100, direction=Compass.SOUTH, kind=CoverKind.BUILDING):
    return dataclasses.replace(s, cover=(Cover(kind, distance, direction),))


def test_cover_beats_retreat_when_it_is_close_and_offered():
    s = _with_cover(OUTGUNNED)
    assert decide(s) is Reason.TAKE_COVER
    assert assess(s).label == "cover"
    assert assess(s, LEGACY).label == "retreat"
    assert assess(OUTGUNNED).label == "retreat"


def test_broken_group_retreats_even_with_cover():
    s = _with_cover(dataclasses.replace(OUTGUNNED, group=Group(1, 0, 1, 2)))
    assert assess(s).label == "retreat"
    s = _with_cover(dataclasses.replace(OUTGUNNED, group=Group(0, 4)))
    assert assess(s).label == "retreat"


@pytest.mark.parametrize(
    "enemy,distance,direction,usable",
    [
        (300, 100, Compass.SOUTH, True),
        (300, 150, Compass.SOUTH, True),
        (300, 200, Compass.SOUTH, False),  # beyond cover_reach
        (300, 100, Compass.NORTH, True),  # toward the tanks, but well short of them
        (100, 150, Compass.NORTH, False),  # past them
        (100, 50, Compass.NORTH, False),  # within cover_enemy_slack of them: they hold it
        (100, 150, Compass.NORTHEAST, False),  # an adjacent compass point may be the same bearing
        (100, 150, Compass.EAST, True),
    ],
)
def test_cover_must_be_close_and_not_past_the_enemy(enemy, distance, direction, usable):
    tanks = Scenario(
        NORTH_MOVE, Group(8), (Contact(2, EnemyKind.TANK, enemy, Compass.NORTH),)
    )
    s = _with_cover(tanks, distance, direction)
    assert (assess(s).label == "cover") is usable, s.render()


def test_enemy_at_the_cover_holds_it():
    s = Scenario(
        NORTH_MOVE,
        Group(8),
        (
            Contact(2, EnemyKind.TANK, 300, Compass.NORTH),
            Contact(1, EnemyKind.SOLDIER, 150, Compass.WEST),
        ),
        (Cover(CoverKind.FOREST, 100, Compass.WEST),),
    )
    assert assess(s).label != "cover"


def test_aircraft_never_make_cover_unusable():
    s = Scenario(
        NORTH_MOVE,
        Group(4),
        (Contact(2, EnemyKind.AIRCRAFT, 50, Compass.SOUTH),),
        (Cover(CoverKind.FOREST, 100, Compass.SOUTH),),
    )
    assert assess(s).label == "cover"


def test_armor_or_aircraft_in_reach_call_for_cover_without_being_much_stronger():
    # 1 aircraft against 12 men is not much stronger, but rifles can't fight it.
    s = Scenario(
        NORTH_MOVE,
        Group(12),
        (Contact(1, EnemyKind.AIRCRAFT, 1500, Compass.EAST),),
        (Cover(CoverKind.BUILDING, 50, Compass.WEST),),
    )
    assert assess(s).label == "cover"
    assert assess(s, LEGACY).label == "continue"
    out_of_reach = dataclasses.replace(
        s, contacts=(Contact(1, EnemyKind.AIRCRAFT, 2500, Compass.EAST),)
    )
    assert assess(out_of_reach).label == "continue"


def test_cover_is_no_answer_to_weak_enemies():
    s = _with_cover(Scenario(NORTH_MOVE, Group(8), (_soldiers(1, 300),)))
    assert assess(s).label == "continue"


def test_label_is_the_best_offered_or_none():
    # A blocked route: flank applies, and continue too (the enemies are clearly weaker).
    s = Scenario(NORTH_MOVE, Group(8), (_soldiers(3, 300),))
    assert assess(s).label == "flank"
    assert assess(s, OptionSet.of("continue", "retreat")).label == "continue"
    assert assess(s, OptionSet.of("cover", "retreat")) == oracle.Verdict(
        None, Reason.NO_OPTION, 0.0
    )


def test_flank_does_not_apply_to_a_much_stronger_force():
    s = Scenario(NORTH_MOVE, Group(8), (_soldiers(20, 300),))
    assert assess(s, OptionSet.of("continue", "flank")).label is None


def test_assess_all_agrees_with_assess_per_set():
    states = [
        _with_cover(OUTGUNNED),
        Scenario(NORTH_MOVE, Group(8), (_soldiers(3, 450),)),
        Scenario(NORTH_MOVE, Group(4, 4)),
    ]
    for s in states:
        verdicts = assess_all(s, subsets(SHIPPED))
        assert verdicts == {o: assess(s, o) for o in subsets(SHIPPED)}
