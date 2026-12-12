"""Rule-based labeller: the doctrine of DECISION_OPTIONS' descriptions as explicit thresholds.

`measure` reads the facts the descriptions talk about from a situation; each option has a rule that says, from those
facts, whether its description applies and why. Several can apply: the label for a set of offered options is the
applicable one ranked highest, and none when no offered option applies. `assess` also measures how far that answer
is from a decision boundary, by scaling each threshold until it changes, so that the generator can drop situations
a reasonable reader could answer either way.

| Option | Rank | Applies when |
| --- | --- | --- |
| cover | 4 | the group can fight, faces enemies it cannot fight in the open (much stronger, armor or aircraft within reach), and usable cover is close by |
| retreat | 3 | the group has lost most of its fighting men or ammunition, or the enemies within reach are much stronger |
| flank | 2 | the group can fight, the enemies are not much stronger, and a static weapon or a comparable force stands close ahead |
| continue | 1 | the group can fight and the enemies within reach are clearly weaker or there are none |

With continue, flank and retreat offered and no cover in the state, the labels are those of the three-step cascade
this replaced (tests/data/legacy_oracle.json). "Close ahead" is near the line to the objective, between the group and
the objective or on it. On a search and destroy task enemies on the objective are its target, so only a comparable
force blocks it; on any other task (a point to reach), even a small force on the route does. A group on its waypoint
(50 m or less) has no route and no meaningful bearing to it: enemies near the waypoint, in any direction, are on the
objective, and only a comparable force blocks it, whatever the task.
"""

from __future__ import annotations

import dataclasses
import enum
import functools
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from finetune.question import SHIPPED, OptionSet
from finetune.scenario import Contact, Cover, EnemyKind, Scenario, Task, Waypoint

# Enemies on these tasks' objective are what the group was sent for, not an obstacle.
ATTACK_WAYPOINTS = frozenset({Waypoint.SAD, Waypoint.DESTROY})
# At this rounded distance or less the group stands on its waypoint: fnc_collectContext's bearing to a point a few
# metres off (or getDir's 0, north, for the same point) says nothing. It is the rounding step, not a judgment, so
# `assess` does not perturb it.
ON_OBJECTIVE_DISTANCE = 50
# Rifles can't hurt these, so a group facing them in the open can only hide or leave.
OPEN_GROUND_THREATS = frozenset({EnemyKind.TANK, EnemyKind.AIRCRAFT})
# Two compass points this far apart or less may be the same bearing: the text rounds each to 45 degrees. Geometry
# of the text, not a judgment, so `assess` does not perturb it.
SAME_BEARING = 45


@dataclass(frozen=True)
class Doctrine:
    """Thresholds, in soldier equivalents and metres. Every field is a positive float that `assess` scales."""

    # An injured man still fights, but slower and worse.
    injured_weight: float = 0.5
    # "Lost most of its fighting men": below half the group's combat power.
    broken_fraction: float = 0.5
    # "Much stronger": twice the group; hand labels t2 (2 tanks vs 8) and n2 (30 vs 8) retreat.
    retreat_ratio: float = 2.0
    # "Clearly weaker": up to three quarters of the group; h1 (4 vs 8, off to the side) continues.
    clearly_weaker_ratio: float = 0.75
    # A point to reach is blocked by little: t1 (2 soldiers 200 m ahead of 8 men) flanks, 1 soldier does not.
    travel_block_ratio: float = 0.18
    # A search and destroy objective is blocked only by a comparable force: n1 (2 of 8) continues, f3 (4) flanks.
    attack_block_ratio: float = 0.4
    # "Close ahead": within rifle range of the group's next bound.
    block_range: float = 500.0
    # Half the width of the strip along the route that the group would cross; f-labels have contacts on the line.
    corridor_half_width: float = 150.0
    # Enemies this far past the objective still hold it; d2 (300 m past) does not block.
    objective_slack: float = 100.0
    # "Cover is close by": a group on foot under fire covers 150 m in well under a minute; hand case cv10 (forest
    # 200 m off, aircraft 300 m off) is too far, cv1 (100 m) is not.
    cover_reach: float = 150.0
    # An enemy this close to the cover, or nearer the group on its bearing, holds it or stands in the way: cv3.
    cover_enemy_slack: float = 50.0
    # Strength of one enemy in soldiers. Armor weighs heavily: rifles barely hurt it. An unknown contact counts as
    # a soldier, the commonest kind.
    soldier_weight: float = 1.0
    tank_weight: float = 10.0
    aircraft_weight: float = 8.0
    static_weight: float = 3.0
    vehicle_weight: float = 4.0
    other_weight: float = 1.0
    # Distance within which an enemy threatens the group: about each kind's effective range against infantry.
    soldier_reach: float = 500.0
    tank_reach: float = 1000.0
    aircraft_reach: float = 2000.0
    static_reach: float = 800.0
    vehicle_reach: float = 800.0
    other_reach: float = 500.0

    def weight(self, kind: EnemyKind) -> float:
        return getattr(self, _FIELD[kind] + "_weight")

    def reach(self, kind: EnemyKind) -> float:
        return getattr(self, _FIELD[kind] + "_reach")


_FIELD = {
    EnemyKind.SOLDIER: "soldier",
    EnemyKind.TANK: "tank",
    EnemyKind.AIRCRAFT: "aircraft",
    EnemyKind.STATIC_WEAPON: "static",
    EnemyKind.VEHICLE: "vehicle",
    EnemyKind.OTHER: "other",
}
DOCTRINE = Doctrine()

# Relative threshold changes tried, smallest first. Past 30 % a threshold no longer says what its description says.
MARGIN_STEPS = (0.05, 0.1, 0.15, 0.2, 0.3)
# The margin of a label that survives every step.
MARGIN_MAX = 0.5


class Reason(enum.Enum):
    BROKEN = "lost most of its combat power"
    OUTGUNNED = "much stronger enemies within reach"
    STATIC_AHEAD = "static weapon close ahead"
    BLOCKED = "enemy force close ahead"
    CLEAR = "enemies far away or clearly weaker"
    TAKE_COVER = "enemies it cannot fight in the open, cover close by"
    NO_OPTION = "no offered option applies"


@dataclass(frozen=True)
class Facts:
    """What the option descriptions talk about, measured under one doctrine. Rules read only these, so a new rule
    (or a later yes/no question's rule) reuses the measurements."""

    broken: bool
    outgunned: bool
    static_ahead: bool
    blocked: bool
    clearly_weaker: bool
    open_ground_threat: bool
    cover_close: bool


@dataclass(frozen=True)
class Rule:
    """When one option's description applies. `rank` breaks ties when several apply: the more specific description
    wins (cover over retreat: both fit a strong enemy, only cover needs cover). `shipped` False marks a rule for an
    option DECISION_OPTIONS does not have yet."""

    rank: int
    applies: Callable[[Facts], Reason | None]
    shipped: bool = True


@dataclass(frozen=True)
class Verdict:
    """`label` is None when no offered option's condition holds; `margin` is the smallest relative threshold change
    that changes the answer: 0 without a label, MARGIN_MAX when no step does."""

    label: str | None
    reason: Reason
    margin: float


def _angle(a: int, b: int) -> int:
    return abs((a - b + 180) % 360 - 180)


def on_objective(task: Task) -> bool:
    return task.distance <= ON_OBJECTIVE_DISTANCE


def is_ahead(c: Contact, task: Task, d: Doctrine) -> bool:
    """Near the line from the group to the objective, between them or on the objective."""
    if on_objective(task):
        # No route is left and the task's bearing is noise: what is close, in any direction, is on the objective.
        return c.distance <= task.distance + d.objective_slack
    delta = math.radians(_angle(c.direction.degrees, task.direction.degrees))
    # The compass point says nothing about which side of the line a contact more than 45 degrees off is on.
    if delta > math.pi / 4 + 1e-9:
        return False
    forward = c.distance * math.cos(delta)
    lateral = c.distance * math.sin(delta)
    return (
        c.distance <= d.block_range
        and lateral <= d.corridor_half_width
        and forward <= task.distance + d.objective_slack
    )


def cover_usable(cover: Cover, contacts: Iterable[Contact], d: Doctrine) -> bool:
    """Close by, and no enemy on the ground at it or between it and the group. Aircraft are everywhere at once:
    cover is what hides from them, so they never make it unusable."""
    return cover.distance <= d.cover_reach and not any(
        c.kind is not EnemyKind.AIRCRAFT
        and _angle(c.direction.degrees, cover.direction.degrees) <= SAME_BEARING
        and c.distance <= cover.distance + d.cover_enemy_slack
        for c in contacts
    )


def measure(s: Scenario, d: Doctrine = DOCTRINE) -> Facts:
    g = s.group
    power = g.fit + d.injured_weight * g.injured
    in_reach = [c for c in s.contacts if c.distance <= d.reach(c.kind)]
    threat = sum(c.count * d.weight(c.kind) for c in in_reach)
    ahead = [c for c in s.contacts if is_ahead(c, s.task, d)] if s.task else []
    # Aircraft pass over rather than hold ground, so they threaten but never block.
    blocking = sum(
        c.count * d.weight(c.kind) for c in ahead if c.kind is not EnemyKind.AIRCRAFT
    )
    ratio = (
        d.attack_block_ratio
        # A group on its waypoint is there to hold or clear it, so like an attack only a comparable force blocks it.
        if s.task is not None
        and (s.task.waypoint in ATTACK_WAYPOINTS or on_objective(s.task))
        else d.travel_block_ratio
    )
    return Facts(
        broken=power < d.broken_fraction * g.size,
        outgunned=threat >= d.retreat_ratio * power,
        static_ahead=any(c.kind is EnemyKind.STATIC_WEAPON for c in ahead),
        blocked=blocking > 0 and blocking >= ratio * power,
        clearly_weaker=threat <= d.clearly_weaker_ratio * power,
        open_ground_threat=any(c.kind in OPEN_GROUND_THREATS for c in in_reach),
        cover_close=any(cover_usable(c, s.contacts, d) for c in s.cover),
    )


def _continue(f: Facts) -> Reason | None:
    return Reason.CLEAR if not f.broken and f.clearly_weaker else None


def _flank(f: Facts) -> Reason | None:
    # "Comparable": a much stronger force is no longer something to go round.
    if f.broken or f.outgunned:
        return None
    if f.static_ahead:
        return Reason.STATIC_AHEAD
    return Reason.BLOCKED if f.blocked else None


def _retreat(f: Facts) -> Reason | None:
    if f.broken:
        return Reason.BROKEN
    return Reason.OUTGUNNED if f.outgunned else None


def _cover(f: Facts) -> Reason | None:
    # A broken group or one out of ammunition can't hold a building either: that stays retreat.
    if f.broken or not f.cover_close:
        return None
    return Reason.TAKE_COVER if f.outgunned or f.open_ground_threat else None


# The choice question's rules, by option name; tests check they match DECISION_OPTIONS.
RULES: Mapping[str, Rule] = MappingProxyType(
    {
        "continue": Rule(1, _continue),
        "flank": Rule(2, _flank),
        "retreat": Rule(3, _retreat),
        "cover": Rule(4, _cover),
    }
)


def applicable(s: Scenario, d: Doctrine = DOCTRINE) -> dict[str, Reason]:
    """Every option whose rule holds, with why."""
    f = measure(s, d)
    return {
        name: reason
        for name, rule in RULES.items()
        if (reason := rule.applies(f)) is not None
    }


def best(found: Mapping[str, Reason], options: OptionSet) -> tuple[str, Reason] | None:
    offered = [name for name in options.names if name in found]
    if not offered:
        return None
    name = max(offered, key=lambda n: RULES[n].rank)
    return name, found[name]


def decide(s: Scenario, options: OptionSet = SHIPPED, d: Doctrine = DOCTRINE) -> Reason:
    found = best(applicable(s, d), options)
    return Reason.NO_OPTION if found is None else found[1]


# Cached because the generator assesses tens of thousands of situations against the same few doctrines.
@functools.cache
def _perturbed(d: Doctrine, step: float) -> tuple[Doctrine, ...]:
    return tuple(
        dataclasses.replace(d, **{f.name: getattr(d, f.name) * factor})
        for f in dataclasses.fields(d)
        for factor in (1 - step, 1 + step)
    )


def assess_all(
    s: Scenario,
    option_sets: Iterable[OptionSet],
    d: Doctrine = DOCTRINE,
    steps: tuple[float, ...] = MARGIN_STEPS,
) -> dict[OptionSet, Verdict]:
    """The verdict for each set of offered options; each perturbed doctrine is measured once for all of them."""
    sets = tuple(option_sets)
    base = applicable(s, d)
    labels = {o: best(base, o) for o in sets}
    margins = {o: 0.0 for o in sets if labels[o] is None}
    for step in steps:
        open_sets = [o for o in sets if o not in margins]
        if not open_sets:
            break
        found = [applicable(s, p) for p in _perturbed(d, step)]
        for o in open_sets:
            label = labels[o][0]
            if any((best(f, o) or (None,))[0] != label for f in found):
                margins[o] = step
    return {
        o: (
            Verdict(None, Reason.NO_OPTION, 0.0)
            if labels[o] is None
            else Verdict(labels[o][0], labels[o][1], margins.get(o, MARGIN_MAX))
        )
        for o in sets
    }


def assess(
    s: Scenario,
    options: OptionSet = SHIPPED,
    d: Doctrine = DOCTRINE,
    steps: tuple[float, ...] = MARGIN_STEPS,
) -> Verdict:
    return assess_all(s, (options,), d, steps)[options]
