import dataclasses
import json
import random

import pytest

from finetune import generate as gen
from finetune.generate import (
    CLASSES,
    OPTION_SETS,
    SPLITS,
    Config,
    Example,
    generate,
    iter_pairs,
    labels_for,
    quotas,
)
from finetune.oracle import assess
from finetune.question import LEGACY, SHIPPED
from finetune.scenario import Compass

STATIONARY = gen.STATIONARY_WAYPOINTS

SMALL = Config(seed=7, train=160, val=48, test=60)


@pytest.fixture(scope="module")
def splits():
    return generate(SMALL)


def test_sizes_and_balance(splits):
    for split in SPLITS:
        examples = splits[split]
        assert len(examples) == SMALL.size(split)
        counts = {label: sum(ex.label == label for ex in examples) for label in CLASSES}
        assert counts == quotas(SMALL.size(split))


def test_deterministic(splits):
    again = generate(SMALL)
    assert {s: [e.to_json() for e in exs] for s, exs in again.items()} == {
        s: [e.to_json() for e in exs] for s, exs in splits.items()
    }
    other = generate(Config(seed=8, train=160, val=48, test=60))
    assert [e.state for e in other["train"]] != [e.state for e in splits["train"]]


def test_no_state_in_two_splits(splits):
    states = [ex.state for split in SPLITS for ex in splits[split]]
    assert len(states) == len(set(states))


def test_labels_are_oracle_labels_with_margin(splits):
    for ex in (ex for split in SPLITS for ex in splits[split]):
        v = assess(ex.scenario)
        assert (v.label, v.margin, v.reason) == (ex.label, ex.margin, ex.reason)
        assert ex.margin >= SMALL.min_margin
        assert ex.labels == labels_for(ex.scenario, SMALL.min_margin)


def test_every_option_set_is_labelled_where_clear(splits):
    examples = [ex for split in SPLITS for ex in splits[split]]
    for ex in examples:
        assert [o for o, _ in ex.labels] == list(OPTION_SETS)
        for o, label in ex.labels:
            v = assess(ex.scenario, o)
            if label is None:
                assert v.label is None or v.margin < SMALL.min_margin
            else:
                assert (label, True) == (v.label, v.margin >= SMALL.min_margin)
    # Cover examples fall back to another option when cover is not offered; some to none clearly ahead.
    fallbacks = {ex.label_for(LEGACY) for ex in examples if ex.label == "cover"}
    assert "retreat" in fallbacks


def test_pairs_stay_in_one_split_and_flip(splits):
    total_pairs = 0
    for split in SPLITS:
        pairs = list(iter_pairs(splits[split]))
        members = [ex for ex in splits[split] if ex.pair is not None]
        assert len(members) == 2 * len(pairs)
        for a, b in pairs:
            assert a.pair == b.id and b.pair == a.id and a.fact == b.fact
            assert a.label != b.label
        total_pairs += len(pairs)
    assert total_pairs == round(
        sum(SMALL.size(s) for s in SPLITS) * SMALL.pair_fraction / 2
    )


def test_diversity(splits):
    examples = [ex for split in SPLITS for ex in splits[split]]
    kinds = {c.kind for ex in examples for c in ex.scenario.contacts}
    assert len(kinds) == 6
    with_cover = sum(bool(ex.scenario.cover) for ex in examples) / len(examples)
    assert 0.3 <= with_cover <= 0.8
    assert {c.kind.value for ex in examples for c in ex.scenario.cover} == {
        "building",
        "forest",
    }
    # Cover examples are not just "cover present": cover is often there for the other labels too.
    for label in ("continue", "retreat", "flank"):
        assert any(ex.scenario.cover for ex in examples if ex.label == label), label
    assert any(ex.scenario.task is None for ex in examples)
    assert any(len(ex.scenario.contacts) >= 3 for ex in examples)
    on_objective = [
        ex.scenario.task
        for ex in examples
        if ex.scenario.task and ex.scenario.task.distance <= 50
    ]
    assert {t.distance for t in on_objective} == {0, 50}
    assert {t.waypoint for t in on_objective} & STATIONARY
    assert {ex.scenario.group.size for ex in examples} >= {1, 12}
    assert len({c.direction for ex in examples for c in ex.scenario.contacts}) == 8
    assert len({ex.fact for ex in examples if ex.fact}) >= 4


def test_every_state_has_known_enemies(splits):
    # fnc_makeDecisions skips the tick without known enemies, so the model is never asked about such a state.
    assert all(ex.scenario.contacts for split in SPLITS for ex in splits[split])


def test_groups_that_can_fight_show_losses(splits):
    examples = [ex for split in SPLITS for ex in splits[split]]
    for label in ("continue", "flank"):
        of = [ex.scenario.group for ex in examples if ex.label == label]
        # About a quarter in the full splits; this small sample varies around that.
        assert sum(g.down > 0 for g in of) / len(of) >= 0.15, label
        assert sum(g.no_ammo > 0 for g in of) / len(of) >= 0.15, label


def test_stationary_tasks_often_on_their_waypoint():
    rng = random.Random(0)
    tasks = [t for t in (gen.sample_task(rng) for _ in range(4000)) if t]
    stationary = [t for t in tasks if t.waypoint in STATIONARY]
    share = sum(t.distance <= 50 for t in stationary) / len(stationary)
    assert 0.3 <= share <= 0.7
    at_zero = [t for t in tasks if t.distance == 0]
    # getDir of the leader's own position is 0: north, unless the leader stands a few metres off the point.
    assert (
        0.3 <= sum(t.direction is Compass.NORTH for t in at_zero) / len(at_zero) <= 0.8
    )
    assert len({t.direction for t in at_zero}) == 8


def test_jsonl_round_trip(tmp_path, splits):
    path = tmp_path / "x.jsonl"
    gen.write_jsonl(path, splits["val"])
    assert [e.to_json() for e in gen.read_jsonl(path)] == [
        e.to_json() for e in splits["val"]
    ]


def test_summary(splits):
    info = gen.summary(SMALL, splits)
    json.dumps(info)
    assert info["splits"]["test"]["examples"] == SMALL.test
    assert sum(info["splits"]["test"]["labels"].values()) == SMALL.test


def test_main_writes_files(tmp_path, capsys):
    out = tmp_path / "data"
    assert (
        gen.main(
            [
                "--out",
                str(out),
                "--train",
                "12",
                "--val",
                "8",
                "--test",
                "8",
                "--seed",
                "1",
            ]
        )
        == 0
    )
    assert [len(gen.read_jsonl(out / f"{s}.jsonl")) for s in SPLITS] == [12, 8, 8]
    assert json.loads((out / "summary.json").read_text())["config"]["seed"] == 1
    assert "train: 12 examples" in capsys.readouterr().out


def test_quotas():
    assert quotas(7) == {"continue": 2, "cover": 2, "flank": 2, "retreat": 1}
    assert sum(quotas(1000).values()) == 1000


@pytest.mark.parametrize(
    "bad", [dict(val=3), dict(pair_fraction=1.0), dict(min_margin=0.0)]
)
def test_config_validation(bad):
    with pytest.raises(ValueError):
        Config(**bad)


def test_pair_fraction_too_high_for_tiny_split():
    with pytest.raises(ValueError):
        generate(Config(seed=0, train=4, val=4, test=4, pair_fraction=0.9))


def test_mutate_changes_one_fact():
    rng = random.Random(3)
    for _ in range(200):
        s = gen.recipe_random(rng)
        changed, fact = gen.mutate(rng, s)
        if changed is None:
            continue
        diffs = [
            s.task != changed.task,
            s.group != changed.group,
            s.contacts != changed.contacts,
            s.cover != changed.cover,
        ]
        assert sum(diffs) <= 1, fact
        if fact in ("distance", "direction", "enemy kind", "enemy count"):
            assert len(s.contacts) == len(changed.contacts)
            assert len(set(s.contacts) - set(changed.contacts)) == 1


def test_merge_adds_up_buckets():
    from finetune.scenario import Compass, Contact, EnemyKind

    a = Contact(2, EnemyKind.SOLDIER, 100, Compass.NORTH)
    merged = gen.merge([a, a, Contact(1, EnemyKind.TANK, 100, Compass.NORTH)])
    assert sorted((c.count, c.kind.value) for c in merged) == [
        (1, "tank"),
        (4, "soldier"),
    ]


def test_example_json_keeps_everything(splits):
    ex = splits["train"][0]
    assert Example.from_json(json.loads(json.dumps(ex.to_json()))) == ex


def test_example_rejects_inconsistent_labels(splits):
    ex = splits["train"][0]
    other = next(c for c in CLASSES if c != ex.label)
    with pytest.raises(ValueError):
        dataclasses.replace(ex, label=other)
    with pytest.raises(ValueError):
        dataclasses.replace(ex, labels=ex.labels[1:])
    bad = tuple((o, "smoke" if o == LEGACY else lbl) for o, lbl in ex.labels)
    with pytest.raises(ValueError):
        dataclasses.replace(ex, labels=bad)


def test_cover_fact_adds_or_removes_cover():
    rng = random.Random(5)
    seen = set()
    while len(seen) < 2:
        s = gen.recipe_cover(rng)
        if rng.random() < 0.5:
            s = dataclasses.replace(s, cover=())
        changed, fact = gen.mutate(rng, s)
        if fact != "cover":
            continue
        assert bool(changed.cover) != bool(s.cover)
        seen.add(bool(s.cover))


def test_shipped_label_is_the_class(splits):
    for ex in splits["test"]:
        assert ex.label_for(SHIPPED) == ex.label
