import json
from pathlib import Path

import pytest

import ablation
import sqf_mirror
from finetune.oracle import RULES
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

ROOT = Path(__file__).resolve().parents[3]
GOLDEN = json.loads(
    (Path(__file__).parent / "data" / "ablation_renderings.json").read_text()
)


def test_ablation_renderings_unchanged():
    # Pinned from tools/ablation.py before the shipped rendering moved to sqf_mirror; the shipped rendering and the
    # question since gained cover.
    for name, render in ablation.RENDERINGS.items():
        assert {s[0]: render(s) for s in ablation.SCENARIOS} == GOLDEN[name], name
    assert {
        "instructions": ablation.INSTRUCTIONS,
        "options": ablation.OPTIONS,
    } == GOLDEN["_question"]


def test_scenario_renders_like_ablation_shipped():
    for s in ablation.SCENARIOS:
        assert from_ablation(s[3], s[4], s[5]).render() == GOLDEN["shipped"][s[0]]


def _rust_states():
    text = (ROOT / "tests" / "model.rs").read_text()
    return [
        line.strip().strip('",')
        for line in text.splitlines()
        if line.strip().startswith('"Task:')
    ]


def test_model_rs_states_match():
    from finetune.handset import CASES

    rendered = {c.scenario.render() for c in CASES}
    states = _rust_states()
    # One per option, cover's being hand case cv14.
    assert len(states) == 4
    assert sum(s in set(GOLDEN["shipped"].values()) for s in states) == 3
    assert all(s in rendered for s in states)


def test_context_format_doc_example():
    doc = (ROOT / "docs" / "reference" / "context-format.md").read_text()
    example = next(line for line in doc.splitlines() if line.startswith("Task: search"))
    s = Scenario(
        Task(Waypoint.SAD, 400, Compass.NORTHEAST),
        Group(4, 1, 1, 2),
        (
            Contact(5, EnemyKind.SOLDIER, 400, Compass.WEST),
            Contact(1, EnemyKind.TANK, 400, Compass.NORTHWEST),
            Contact(2, EnemyKind.SOLDIER, 200, Compass.WEST),
            Contact(4, EnemyKind.SOLDIER, 400, Compass.EAST),
        ),
        (
            Cover(CoverKind.FOREST, 150, Compass.SOUTH),
            Cover(CoverKind.BUILDING, 50, Compass.EAST),
        ),
    )
    assert s.render() == example


def test_sqf_test_expectations():
    # The expectations in addons/decision/tests/collectContext.sqf.
    quiet = Scenario(None, Group(2))
    assert quiet.render() == (
        "Task: none. Group of 2 men: 2 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated."
        " Known enemies: none. Cover: none nearby."
    )
    house = Scenario(
        None, Group(1), (), (Cover(CoverKind.BUILDING, 100, Compass.EAST),)
    )
    contact = Scenario(
        Task(Waypoint.SAD, 400, Compass.NORTHEAST),
        Group(1, 1, 1, 2),
        (
            Contact(1, EnemyKind.SOLDIER, 450, Compass.NORTHWEST),
            Contact(2, EnemyKind.SOLDIER, 150, Compass.NORTH),
            Contact(1, EnemyKind.SOLDIER, 250, Compass.EAST),
        ),
    )
    sqf = (ROOT / "addons" / "decision" / "tests" / "collectContext.sqf").read_text()
    assert f'[_text, "{quiet.render()}"]' in sqf
    assert f'[_text, "{contact.render()}"]' in sqf
    assert f'[_text, "{house.render()}"]' in sqf
    assert f'[_text, "{Scenario(None, Group(1)).render()}"]' in sqf


def test_sqf_action_test_states():
    # The states addons/decision/tests/actions.sqf stages: hand cases h1w, a2, d1 and cv14.
    from finetune.handset import CASES

    by_id = {c.id: c for c in CASES}
    sqf = (ROOT / "addons" / "decision" / "tests" / "actions.sqf").read_text()
    for case_id in ("h1w", "a2", "d1", "cv14"):
        assert f'[_state, "{by_id[case_id].scenario.render()}"]' in sqf, case_id


@pytest.mark.parametrize(
    "kind,one,many",
    [
        (EnemyKind.SOLDIER, "1 soldier", "3 soldiers"),
        (EnemyKind.TANK, "1 tank", "3 tanks"),
        (EnemyKind.AIRCRAFT, "1 aircraft", "3 aircraft"),
        (EnemyKind.STATIC_WEAPON, "1 static weapon", "3 static weapons"),
        (EnemyKind.VEHICLE, "1 vehicle", "3 vehicles"),
        (EnemyKind.OTHER, "1 other contact", "3 other contacts"),
    ],
)
def test_plurals(kind, one, many):
    for n, noun in ((1, one), (3, many)):
        s = Scenario(None, Group(1), (Contact(n, kind, 100, Compass.SOUTH),))
        assert s.render().endswith(
            f"Known enemies: {noun} 100 m to the south. Cover: none nearby."
        )


def test_lone_man_is_singular():
    assert (
        "Group of 1 man: 0 fit, 0 out of ammunition, 1 injured"
        in Scenario(None, Group(0, 0, 1)).render()
    )


@pytest.mark.parametrize(
    "waypoint,action",
    [
        (Waypoint.MOVE, "move to"),
        (Waypoint.SAD, "search and destroy at"),
        (Waypoint.GUARD, "guard at"),
        (Waypoint.GETOUT, "getout at"),
    ],
)
def test_task_wording(waypoint, action):
    s = Scenario(Task(waypoint, 350, Compass.SOUTHWEST), Group(1))
    assert s.render().startswith(f"Task: {action} a point 350 m to the southwest. ")


def test_contacts_sort_by_distance_kind_direction():
    s = Scenario(
        None,
        Group(1),
        (
            Contact(1, EnemyKind.VEHICLE, 100, Compass.NORTH),
            Contact(2, EnemyKind.SOLDIER, 100, Compass.WEST),
            Contact(1, EnemyKind.SOLDIER, 100, Compass.EAST),
            Contact(1, EnemyKind.AIRCRAFT, 100, Compass.NORTH),
            Contact(1, EnemyKind.STATIC_WEAPON, 50, Compass.NORTH),
        ),
    )
    assert s.render().endswith(
        "Known enemies: 1 static weapon 50 m to the north; 1 aircraft 100 m to the north;"
        " 1 soldier 100 m to the east; 2 soldiers 100 m to the west; 1 vehicle 100 m to the north."
        " Cover: none nearby."
    )


def test_contact_order_does_not_matter():
    a = Contact(1, EnemyKind.TANK, 300, Compass.EAST)
    b = Contact(2, EnemyKind.SOLDIER, 200, Compass.EAST)
    assert Scenario(None, Group(3), (a, b)) == Scenario(None, Group(3), (b, a))


@pytest.mark.parametrize(
    "build",
    [
        lambda: Task(Waypoint.MOVE, 125, Compass.NORTH),
        lambda: Task(Waypoint.MOVE, -50, Compass.NORTH),
        lambda: Contact(0, EnemyKind.SOLDIER, 100, Compass.NORTH),
        lambda: Contact(1, EnemyKind.SOLDIER, 120, Compass.NORTH),
        lambda: Group(0),
        lambda: Group(2, -1),
        lambda: Cover(CoverKind.BUILDING, sqf_mirror.COVER_RADIUS + 50, Compass.NORTH),
        lambda: Cover(CoverKind.FOREST, 75, Compass.NORTH),
        lambda: Scenario(
            None,
            Group(1),
            (),
            (
                Cover(CoverKind.FOREST, 50, Compass.NORTH),
                Cover(CoverKind.FOREST, 100, Compass.SOUTH),
            ),
        ),
        lambda: Scenario(
            None,
            Group(1),
            (
                Contact(1, EnemyKind.SOLDIER, 100, Compass.NORTH),
                Contact(2, EnemyKind.SOLDIER, 100, Compass.NORTH),
            ),
        ),
    ],
)
def test_invalid_states_are_rejected(build):
    with pytest.raises(ValueError):
        build()


def test_json_round_trip():
    s = Scenario(
        Task(Waypoint.HOLD, 200, Compass.WEST),
        Group(3, 1, 1, 1),
        (Contact(2, EnemyKind.OTHER, 650, Compass.SOUTHEAST),),
        (Cover(CoverKind.FOREST, 150, Compass.EAST),),
    )
    assert Scenario.from_json(json.loads(json.dumps(s.to_json()))) == s
    assert Scenario.from_json(Scenario(None, Group(1)).to_json()) == Scenario(
        None, Group(1)
    )


def test_enums_match_sqf():
    assert tuple(c.value for c in Compass) == sqf_mirror.COMPASS_POINTS
    assert [c.degrees for c in Compass] == list(range(0, 360, 45))
    assert set(RULES) >= set(sqf_mirror.sqf_question()[1])
    assert [k.value for k in EnemyKind] == list(sqf_mirror.KIND_NOUNS)
    assert tuple(k.value for k in CoverKind) == sqf_mirror.COVER_KINDS


def test_cover_sentence():
    s = Scenario(
        None,
        Group(1),
        (),
        (
            Cover(CoverKind.FOREST, 100, Compass.WEST),
            Cover(CoverKind.BUILDING, 50, Compass.NORTH),
        ),
    )
    # fnc_findCover lists the building first, whatever is nearer.
    assert s.render().endswith(
        "Known enemies: none. Cover: building 50 m to the north; forest 100 m to the west."
    )
    assert Scenario(None, Group(1)).render().endswith(" Cover: none nearby.")


def test_cover_radius_is_read_from_sqf():
    assert sqf_mirror.COVER_RADIUS == int(sqf_mirror.sqf_define("COVER_RADIUS"))
    assert sqf_mirror.COVER_RADIUS % 50 == 0


def test_rust_test_options_are_the_sqf_ones():
    # tests/common/mod.rs passes DECISION_OPTIONS as SQF's `str` renders them.
    text = (ROOT / "tests" / "common" / "mod.rs").read_text()
    line = next(
        line for line in text.splitlines() if line.startswith("pub const OPTIONS")
    )
    _, options = sqf_mirror.sqf_question()
    assert line == (
        'pub const OPTIONS: &str = r#"['
        + ",".join(f'["{k}","{v}"]' for k, v in options.items())
        + ']"#;'
    )
