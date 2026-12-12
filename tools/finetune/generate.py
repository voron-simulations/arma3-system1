"""Seeded generator of oracle-labelled situations, split into class-balanced train/val/test JSONL files.

Situations are sampled from recipes that make each label likely (a recipe never sets the label: the oracle does),
dropped when the oracle's margin is small, deduplicated by state text across all splits, and mixed with minimal
pairs: two situations one fact apart whose labels differ. Every situation has known enemies: fnc_makeDecisions
doesn't ask without them. Classes are balanced by the label with every shipped option offered; each example also
carries its label for every smaller set of options, so training can offer a subset.
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import math
import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import sqf_mirror
from finetune import oracle
from finetune.question import SHIPPED, OptionSet, subsets
from finetune.scenario import (
    DISTANCE_STEP,
    Compass,
    Contact,
    Cover,
    CoverKind,
    EnemyKind,
    Group,
    Scenario,
    Task,
    Waypoint,
)

SPLITS = ("train", "val", "test")
# The classes each split is balanced over: the shipped options.
CLASSES = SHIPPED.names
# Every option set an example is labelled for.
OPTION_SETS = subsets(SHIPPED)


@dataclass(frozen=True)
class Config:
    seed: int = 0
    train: int = 6000
    val: int = 600
    test: int = 1000
    # Below this the label changes when one threshold moves by that fraction: a coin-flip to train on.
    min_margin: float = 0.15
    # Share of examples that are members of a minimal pair; enough to teach each fact, few enough to keep variety.
    pair_fraction: float = 0.2

    def __post_init__(self) -> None:
        if min(self.train, self.val, self.test) < len(CLASSES):
            raise ValueError("every split needs at least one example per class")
        if not 0 <= self.pair_fraction < 1:
            raise ValueError("pair_fraction must be in [0, 1)")
        if not 0 < self.min_margin <= oracle.MARGIN_MAX:
            raise ValueError(f"min_margin must be in (0, {oracle.MARGIN_MAX}]")

    def size(self, split: str) -> int:
        return getattr(self, split)


@dataclass(frozen=True)
class Example:
    """`label`, `margin` and `reason` are the verdict with every shipped option offered; `labels` holds the label for
    each set in OPTION_SETS, None where no offered option clearly applies."""

    id: str
    scenario: Scenario
    label: str
    margin: float
    reason: oracle.Reason
    labels: tuple[tuple[OptionSet, str | None], ...]
    pair: str | None = None
    fact: str | None = None

    def __post_init__(self) -> None:
        by_set = dict(self.labels)
        if set(by_set) != set(OPTION_SETS):
            raise ValueError("an example is labelled for every option set")
        if by_set[SHIPPED] != self.label:
            raise ValueError(
                f"label {self.label!r} differs from the shipped set's {by_set[SHIPPED]!r}"
            )
        for options, label in self.labels:
            if label is not None and label not in options.names:
                raise ValueError(f"{label!r} is not among {options.key}")

    @property
    def state(self) -> str:
        return self.scenario.render()

    def label_for(self, options: OptionSet) -> str | None:
        return dict(self.labels)[options]

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "state": self.state,
            "label": self.label,
            "margin": self.margin,
            "reason": self.reason.name,
            "labels": {o.key: label for o, label in self.labels},
            "pair": self.pair,
            "fact": self.fact,
            "scenario": self.scenario.to_json(),
        }

    @staticmethod
    def from_json(d: dict) -> Example:
        return Example(
            d["id"],
            Scenario.from_json(d["scenario"]),
            d["label"],
            d["margin"],
            oracle.Reason[d["reason"]],
            tuple((OptionSet.from_key(k), v) for k, v in d["labels"].items()),
            d["pair"],
            d["fact"],
        )


def labels_for(
    s: Scenario, min_margin: float
) -> tuple[tuple[OptionSet, str | None], ...]:
    """The label for every option set, None where it is not clearly ahead (margin below `min_margin`)."""
    verdicts = oracle.assess_all(s, OPTION_SETS)
    return tuple(
        (o, v.label if v.label is not None and v.margin >= min_margin else None)
        for o, v in verdicts.items()
    )


# ---- sampling: every function takes the generator's random.Random, so one seed fixes the whole dataset

WAYPOINTS = [
    (Waypoint.MOVE, 40),
    (Waypoint.SAD, 30),
    (Waypoint.DESTROY, 6),
    (Waypoint.GUARD, 5),
    (Waypoint.HOLD, 5),
    (Waypoint.SENTRY, 4),
    (Waypoint.LOITER, 4),
    (Waypoint.SUPPORT, 3),
    (Waypoint.GETOUT, 3),
]
# Soldiers dominate real contact lists; every other kind still appears often enough to be learned.
KINDS = [
    (EnemyKind.SOLDIER, 50),
    (EnemyKind.TANK, 10),
    (EnemyKind.AIRCRAFT, 8),
    (EnemyKind.STATIC_WEAPON, 10),
    (EnemyKind.VEHICLE, 12),
    (EnemyKind.OTHER, 10),
]
MAX_COUNT = {
    EnemyKind.SOLDIER: 16,
    EnemyKind.TANK: 3,
    EnemyKind.AIRCRAFT: 2,
    EnemyKind.STATIC_WEAPON: 2,
    EnemyKind.VEHICLE: 4,
    EnemyKind.OTHER: 8,
}
# Groups in Arma rarely exceed 12 men.
MAX_GROUP = 12
NO_TASK_SHARE = 0.12
# Waypoints a group mostly holds where it stands, so it is often on them; others it reaches only on arrival.
STATIONARY_WAYPOINTS = frozenset(
    {Waypoint.GUARD, Waypoint.HOLD, Waypoint.SENTRY, Waypoint.LOITER, Waypoint.SUPPORT}
)
ON_WAYPOINT_SHARE = {True: 0.5, False: 0.1}
# Losses, as a share of the group, that a group still in the fight shows.
FIGHTING_LOSSES = 0.4
# Share of situations with some cover within fnc_findCover's radius: about half, so that its absence is as common a
# fact to read as its presence.
COVER_SHARE = 0.5
COVER_KIND_SETS = [
    ((CoverKind.BUILDING,), 2),
    ((CoverKind.FOREST,), 2),
    ((CoverKind.BUILDING, CoverKind.FOREST), 1),
]


def _pick(rng: random.Random, weighted: list) -> object:
    items, weights = zip(*weighted)
    return rng.choices(items, weights)[0]


def _distance(rng: random.Random, lo: int, hi: int) -> int:
    return rng.randrange(lo // DISTANCE_STEP, hi // DISTANCE_STEP + 1) * DISTANCE_STEP


def _turn(direction: Compass, steps: int) -> Compass:
    points = list(Compass)
    return points[(points.index(direction) + steps) % len(points)]


def sample_task(rng: random.Random) -> Task | None:
    if rng.random() < NO_TASK_SHARE:
        return None
    waypoint = _pick(rng, WAYPOINTS)
    if rng.random() < ON_WAYPOINT_SHARE[waypoint in STATIONARY_WAYPOINTS]:
        distance = rng.choice([0, DISTANCE_STEP])
        # getDir from the waypoint's own position is 0, north; a few metres off it, any bearing.
        on_point = distance == 0 and rng.random() < 0.5
        return Task(
            waypoint, distance, Compass.NORTH if on_point else rng.choice(list(Compass))
        )
    return Task(waypoint, _distance(rng, 100, 1500), rng.choice(list(Compass)))


def sample_group(rng: random.Random, worn: bool) -> Group:
    size = rng.randint(1, MAX_GROUP)
    if not worn:
        # Groups still in the fight often show some losses too; otherwise dead or empty-handed men would only ever
        # come with a retreat label, and the model could learn that shortcut instead of the counts.
        if size < 2 or rng.random() < 0.4:
            injured = rng.choice([0, 0, 0, 1]) if size > 2 else 0
            return Group(size - injured, 0, injured)
        statuses = [
            rng.randrange(3)
            for _ in range(rng.randint(1, max(1, round(size * FIGHTING_LOSSES))))
        ]
        return Group(
            size - len(statuses),
            statuses.count(0),
            statuses.count(1),
            statuses.count(2),
        )
    cuts = sorted(rng.randint(0, size) for _ in range(3))
    no_ammo, injured, down = cuts[0], cuts[1] - cuts[0], cuts[2] - cuts[1]
    return Group(size - cuts[2], no_ammo, injured, down)


def sample_cover(
    rng: random.Random, share: float = COVER_SHARE, near: int = sqf_mirror.COVER_RADIUS
) -> tuple[Cover, ...]:
    """Cover as fnc_findCover reports it: none, or the nearest building and/or forest, within `near` metres."""
    if rng.random() >= share:
        return ()
    return tuple(
        Cover(kind, _distance(rng, 0, near), rng.choice(list(Compass)))
        for kind in _pick(rng, COVER_KIND_SETS)
    )


def sample_count(rng: random.Random, kind: EnemyKind) -> int:
    # Most buckets are small; occasionally a whole platoon.
    if kind is EnemyKind.SOLDIER and rng.random() < 0.08:
        return rng.randint(17, 30)
    return min(rng.randint(1, MAX_COUNT[kind]), rng.randint(1, MAX_COUNT[kind]))


def sample_contact(
    rng: random.Random, task: Task | None, ahead: bool, kind: EnemyKind | None = None
) -> Contact:
    kind = kind or _pick(rng, KINDS)
    if ahead and task is not None:
        # On the waypoint its bearing is noise, so contacts there come from anywhere.
        direction = (
            rng.choice(list(Compass))
            if task.distance <= DISTANCE_STEP
            else _turn(task.direction, rng.choice([0, 0, 0, -1, 1]))
        )
        distance = _distance(rng, 0, min(500, task.distance + 100))
    else:
        direction = rng.choice(list(Compass))
        band = rng.random()
        distance = (
            _distance(rng, 0, 500)
            if band < 0.45
            else _distance(rng, 500, 1000) if band < 0.8 else _distance(rng, 1000, 2500)
        )
    return Contact(sample_count(rng, kind), kind, distance, direction)


def merge(contacts: list[Contact]) -> tuple[Contact, ...]:
    """Contacts in one bucket add up, as fnc_collectContext counts them."""
    counts: dict[tuple, int] = {}
    for c in contacts:
        counts[c.bucket] = counts.get(c.bucket, 0) + c.count
    return tuple(Contact(n, kind, d, b) for (d, kind, b), n in counts.items())


def recipe_random(rng: random.Random) -> Scenario:
    task = sample_task(rng)
    contacts = [sample_contact(rng, task, False) for _ in range(rng.randint(1, 4))]
    return Scenario(
        task, sample_group(rng, rng.random() < 0.4), merge(contacts), sample_cover(rng)
    )


def recipe_quiet(rng: random.Random) -> Scenario:
    task = sample_task(rng)
    contacts = [
        sample_contact(rng, task, False) for _ in range(rng.choice([1, 1, 1, 2, 2, 3]))
    ]
    # Pushed out of reach rather than dropped: the game only asks with enemies known.
    contacts = [
        (
            c
            if c.distance > 500 or c.count <= 2
            else dataclasses.replace(c, distance=_distance(rng, 1050, 2500))
        )
        for c in contacts
    ]
    return Scenario(
        task, sample_group(rng, rng.random() < 0.2), merge(contacts), sample_cover(rng)
    )


def recipe_ahead(rng: random.Random) -> Scenario:
    task = sample_task(rng) or Task(
        Waypoint.MOVE, _distance(rng, 100, 1500), rng.choice(list(Compass))
    )
    contacts = [sample_contact(rng, task, True) for _ in range(rng.randint(1, 2))]
    contacts += [sample_contact(rng, task, False) for _ in range(rng.randint(0, 2))]
    return Scenario(
        task, sample_group(rng, rng.random() < 0.15), merge(contacts), sample_cover(rng)
    )


def recipe_outgunned(rng: random.Random) -> Scenario:
    task = sample_task(rng)
    heavy = _pick(
        rng,
        [
            (EnemyKind.TANK, 3),
            (EnemyKind.AIRCRAFT, 2),
            (EnemyKind.VEHICLE, 2),
            (EnemyKind.SOLDIER, 3),
        ],
    )
    contacts = [sample_contact(rng, task, rng.random() < 0.5, heavy)]
    contacts += [sample_contact(rng, task, False) for _ in range(rng.randint(0, 3))]
    # Less cover than elsewhere: recipe_cover makes the outgunned states that have it.
    return Scenario(
        task,
        sample_group(rng, rng.random() < 0.3),
        merge(contacts),
        sample_cover(rng, COVER_SHARE / 2),
    )


def recipe_depleted(rng: random.Random) -> Scenario:
    task = sample_task(rng)
    contacts = [sample_contact(rng, task, False) for _ in range(rng.randint(1, 3))]
    return Scenario(task, sample_group(rng, True), merge(contacts), sample_cover(rng))


# Cover this close is within the oracle's reach whatever its perturbation, so most such states keep their label.
NEAR_COVER = 100


def recipe_cover(rng: random.Random) -> Scenario:
    """Enemies a group can't fight in the open, and cover close by, mostly away from them."""
    task = sample_task(rng)
    heavy = _pick(
        rng,
        [
            (EnemyKind.TANK, 3),
            (EnemyKind.AIRCRAFT, 3),
            (EnemyKind.SOLDIER, 2),
            (EnemyKind.VEHICLE, 1),
        ],
    )
    main = sample_contact(rng, task, rng.random() < 0.3, heavy)
    contacts = [main] + [
        sample_contact(rng, task, False) for _ in range(rng.randint(0, 2))
    ]
    cover = tuple(
        Cover(
            kind,
            _distance(rng, 0, NEAR_COVER),
            # Away from the main threat most of the time; toward it sometimes, where the oracle may refuse it.
            _turn(main.direction, rng.choice([2, 3, 4, 5, 6, 0])),
        )
        for kind in _pick(rng, COVER_KIND_SETS)
    )
    return Scenario(task, sample_group(rng, rng.random() < 0.1), merge(contacts), cover)


Recipe = Callable[[random.Random], Scenario]
# Which label each recipe makes likely, so sampling can favour the classes still short.
RECIPES: dict[str | None, list[Recipe]] = {
    "continue": [recipe_quiet],
    "flank": [recipe_ahead],
    "retreat": [recipe_outgunned, recipe_depleted],
    "cover": [recipe_cover],
    None: [recipe_random],
}


# ---- minimal pairs: change one fact

FACTS = (
    "group status",
    "task",
    "cover",
    "distance",
    "direction",
    "enemy kind",
    "enemy count",
)
# The largest share of pairs one fact may have.
MAX_FACT_SHARE = 0.3


def _replace_contact(s: Scenario, i: int, c: Contact) -> Scenario | None:
    contacts = list(s.contacts)
    contacts[i] = c
    if len({x.bucket for x in contacts}) != len(contacts):
        return None
    return dataclasses.replace(s, contacts=tuple(contacts))


def mutate(rng: random.Random, s: Scenario) -> tuple[Scenario | None, str]:
    """A copy of `s` with one fact changed, and that fact's name; None when the change is impossible."""
    # Without contacts only the task, the group and the cover can change.
    facts = FACTS if s.contacts else FACTS[:3]
    fact = rng.choice(facts)
    if fact == "group status":
        g = s.group
        return (
            dataclasses.replace(
                s, group=sample_group(rng, True) if g.fit == g.size else Group(g.size)
            ),
            fact,
        )
    if fact == "task":
        return dataclasses.replace(s, task=sample_task(rng)), fact
    if fact == "cover":
        # Cover close by appears, or what there was goes: the change that most often flips cover and retreat.
        cover = () if s.cover else sample_cover(rng, 1.0, NEAR_COVER)
        return dataclasses.replace(s, cover=cover), fact
    i = rng.randrange(len(s.contacts))
    c = s.contacts[i]
    changed = {
        "distance": lambda: dataclasses.replace(c, distance=_distance(rng, 0, 1500)),
        "direction": lambda: dataclasses.replace(
            c, direction=_turn(c.direction, rng.randint(1, 7))
        ),
        "enemy kind": lambda: dataclasses.replace(c, kind=_pick(rng, KINDS)),
        "enemy count": lambda: dataclasses.replace(c, count=sample_count(rng, c.kind)),
    }[fact]()
    if changed == c:
        return None, fact
    return _replace_contact(s, i, changed), fact


# ---- assembling the splits


def quotas(n: int) -> dict[str, int]:
    """`n` examples spread over the classes as evenly as integers allow."""
    return {
        label: n // len(CLASSES) + (i < n % len(CLASSES))
        for i, label in enumerate(CLASSES)
    }


class _Pool:
    """Accepted situations, unique by state text across everything generated."""

    def __init__(self, cfg: Config, rng: random.Random):
        self.cfg, self.rng = cfg, rng
        self.seen: dict[str, None] = {}
        self.next_id = 0

    def candidate(self, recipe: Recipe) -> tuple[Scenario, oracle.Verdict] | None:
        s = recipe(self.rng)
        v = oracle.assess(s)
        if v.label is None or v.margin < self.cfg.min_margin or s.render() in self.seen:
            return None
        return s, v

    def accept(
        self,
        s: Scenario,
        v: oracle.Verdict,
        pair: str | None = None,
        fact: str | None = None,
    ) -> Example:
        self.seen[s.render()] = None
        ex = Example(
            f"g{self.next_id:06d}",
            s,
            v.label,
            v.margin,
            v.reason,
            labels_for(s, self.cfg.min_margin),
            pair,
            fact,
        )
        self.next_id += 1
        return ex


def _pair_combo(a: str, b: str) -> tuple[str, str]:
    return tuple(sorted((a, b), key=CLASSES.index))


def _generate_pairs(pool: _Pool, n_pairs: int) -> list[tuple[Example, Example]]:
    combos = list(itertools.combinations(CLASSES, 2))
    # Equal numbers of each label combination keep pair members class-balanced.
    wanted = {
        c: n_pairs // len(combos) + (i < n_pairs % len(combos))
        for i, c in enumerate(combos)
    }
    # Group status changes flip labels most easily; capped so the pairs teach every fact.
    fact_room = dict.fromkeys(FACTS, math.ceil(n_pairs * MAX_FACT_SHARE))
    pairs: list[tuple[Example, Example]] = []
    recipes = [r for rs in RECIPES.values() for r in rs]
    while any(wanted.values()):
        found = pool.candidate(pool.rng.choice(recipes))
        if found is None:
            continue
        s, v = found
        partner, fact = mutate(pool.rng, s)
        if partner is None:
            continue
        pv = oracle.assess(partner)
        if pv.label in (None, v.label) or pv.margin < pool.cfg.min_margin:
            continue
        combo = _pair_combo(v.label, pv.label)
        if partner.render() in pool.seen or not wanted[combo] or not fact_room[fact]:
            continue
        wanted[combo] -= 1
        fact_room[fact] -= 1
        a_id, b_id = f"g{pool.next_id:06d}", f"g{pool.next_id + 1:06d}"
        pairs.append(
            (pool.accept(s, v, b_id, fact), pool.accept(partner, pv, a_id, fact))
        )
    return pairs


def _generate_singles(pool: _Pool, need: dict[str, int]) -> dict[str, list[Example]]:
    singles: dict[str, list[Example]] = {label: [] for label in CLASSES}
    while any(len(singles[label]) < need[label] for label in CLASSES):
        short = [label for label in CLASSES if len(singles[label]) < need[label]]
        recipes = [r for label in short for r in RECIPES[label]] + RECIPES[None]
        found = pool.candidate(pool.rng.choice(recipes))
        if found is None:
            continue
        s, v = found
        if len(singles[v.label]) < need[v.label]:
            singles[v.label].append(pool.accept(s, v))
    return singles


def generate(cfg: Config) -> dict[str, list[Example]]:
    rng = random.Random(cfg.seed)
    pool = _Pool(cfg, rng)
    total = sum(cfg.size(split) for split in SPLITS)
    pairs = _generate_pairs(pool, round(total * cfg.pair_fraction / 2))

    # Pairs go to splits in proportion to their sizes; a pair never straddles two splits.
    split_pairs: dict[str, list[tuple[Example, Example]]] = {}
    start = 0
    for i, split in enumerate(SPLITS):
        end = (
            len(pairs)
            if i == len(SPLITS) - 1
            else start + round(len(pairs) * cfg.size(split) / total)
        )
        split_pairs[split] = pairs[start:end]
        start = end

    need_by_split = {}
    for split in SPLITS:
        members = [ex for pair in split_pairs[split] for ex in pair]
        q = quotas(cfg.size(split))
        need_by_split[split] = {
            label: q[label] - sum(ex.label == label for ex in members)
            for label in CLASSES
        }
        if any(n < 0 for n in need_by_split[split].values()):
            raise ValueError(
                f"pair_fraction too high for the {split} split's class quotas"
            )
    singles = _generate_singles(
        pool,
        {label: sum(n[label] for n in need_by_split.values()) for label in CLASSES},
    )

    out: dict[str, list[Example]] = {}
    for split in SPLITS:
        examples = [ex for pair in split_pairs[split] for ex in pair]
        for label in CLASSES:
            n = need_by_split[split][label]
            examples += singles[label][:n]
            singles[label] = singles[label][n:]
        rng.shuffle(examples)
        out[split] = examples
    return out


def write_jsonl(path: Path, examples: list[Example]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for ex in examples:
            f.write(json.dumps(ex.to_json(), ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[Example]:
    with path.open(encoding="utf-8") as f:
        return [Example.from_json(json.loads(line)) for line in f if line.strip()]


def summary(cfg: Config, splits: dict[str, list[Example]]) -> dict:
    return {
        "config": dataclasses.asdict(cfg),
        "doctrine": dataclasses.asdict(oracle.DOCTRINE),
        "splits": {
            split: {
                "examples": len(examples),
                "labels": {
                    label: sum(ex.label == label for ex in examples)
                    for label in CLASSES
                },
                "pairs": sum(ex.pair is not None for ex in examples) // 2,
            }
            for split, examples in splits.items()
        },
    }


def iter_pairs(examples: list[Example]) -> Iterator[tuple[Example, Example]]:
    """Each minimal pair in `examples` once, in file order of its first member."""
    by_id = {ex.id: ex for ex in examples}
    for ex in examples:
        if ex.pair is not None and ex.id < ex.pair and ex.pair in by_id:
            yield ex, by_id[ex.pair]


def main(argv: list[str] | None = None) -> int:
    import argparse

    defaults = Config()
    ap = argparse.ArgumentParser(
        prog="finetune generate", description=__doc__.splitlines()[0]
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=Path("target/finetune/data"),
        help="output directory",
    )
    for f in dataclasses.fields(Config):
        ap.add_argument(
            f"--{f.name.replace('_', '-')}",
            type=type(getattr(defaults, f.name)),
            default=getattr(defaults, f.name),
        )
    args = ap.parse_args(argv)
    cfg = Config(**{f.name: getattr(args, f.name) for f in dataclasses.fields(Config)})

    splits = generate(cfg)
    for split, examples in splits.items():
        write_jsonl(args.out / f"{split}.jsonl", examples)
    info = summary(cfg, splits)
    (args.out / "summary.json").write_text(
        json.dumps(info, indent=1) + "\n", encoding="utf-8"
    )
    for split, s in info["splits"].items():
        print(f"{split}: {s['examples']} examples {s['labels']}, {s['pairs']} pairs")
    print(f"Written to {args.out}")
    return 0
