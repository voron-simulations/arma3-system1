"""Rule-based labeller: the doctrine of DECISION_OPTIONS' descriptions as explicit thresholds.

`decide` applies the rules; `assess` also measures how far the answer is from a decision boundary, by scaling each
threshold until the answer changes, so that the generator can drop situations a reasonable reader could answer
either way. Rules, in order:

1. retreat when the group has lost most of its fighting men or ammunition (the two leave it without combat power);
2. retreat when the enemies within reach are much stronger than the group, armor counting heavily;
3. flank when a static weapon, or a comparable force, stands close ahead: near the line to the objective, between
   the group and the objective or on it. On a search and destroy task enemies on the objective are its target, so
   only a comparable force blocks it; on any other task (a point to reach), even a small force on the route does.
   A group on its waypoint (50 m or less) has no route and no meaningful bearing to it: enemies near the waypoint,
   in any direction, are on the objective, and only a comparable force blocks it, whatever the task;
4. continue when the enemies within reach are clearly weaker or there are none;
5. otherwise no option's condition holds (a comparable force close by, not in the way): no label.
"""

from __future__ import annotations

import dataclasses
import enum
import functools
import math
from dataclasses import dataclass

from finetune.scenario import Contact, EnemyKind, Label, Scenario, Task, Waypoint

# Enemies on these tasks' objective are what the group was sent for, not an obstacle.
ATTACK_WAYPOINTS = frozenset({Waypoint.SAD, Waypoint.DESTROY})
# At this rounded distance or less the group stands on its waypoint: fnc_collectContext's bearing to a point a few
# metres off (or getDir's 0, north, for the same point) says nothing. It is the rounding step, not a judgment, so
# `assess` does not perturb it.
ON_OBJECTIVE_DISTANCE = 50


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
    NO_OPTION = "comparable enemies close by but not in the way"


_LABELS = {
    Reason.BROKEN: Label.RETREAT,
    Reason.OUTGUNNED: Label.RETREAT,
    Reason.STATIC_AHEAD: Label.FLANK,
    Reason.BLOCKED: Label.FLANK,
    Reason.CLEAR: Label.CONTINUE,
    Reason.NO_OPTION: None,
}


@dataclass(frozen=True)
class Verdict:
    """`label` is None when no option's condition holds; `margin` is the smallest relative threshold change that
    changes the answer: 0 without a label, MARGIN_MAX when no step does."""

    label: Label | None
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


def decide(s: Scenario, d: Doctrine = DOCTRINE) -> Reason:
    g = s.group
    power = g.fit + d.injured_weight * g.injured
    if power < d.broken_fraction * g.size:
        return Reason.BROKEN
    threat = sum(
        c.count * d.weight(c.kind) for c in s.contacts if c.distance <= d.reach(c.kind)
    )
    if threat >= d.retreat_ratio * power:
        return Reason.OUTGUNNED
    if s.task is not None:
        ahead = [c for c in s.contacts if is_ahead(c, s.task, d)]
        if any(c.kind is EnemyKind.STATIC_WEAPON for c in ahead):
            return Reason.STATIC_AHEAD
        # Aircraft pass over rather than hold ground, so they threaten but never block.
        blocking = sum(
            c.count * d.weight(c.kind)
            for c in ahead
            if c.kind is not EnemyKind.AIRCRAFT
        )
        ratio = (
            d.attack_block_ratio
            # A group on its waypoint is there to hold or clear it, so like an attack only a comparable force
            # blocks it.
            if s.task.waypoint in ATTACK_WAYPOINTS or on_objective(s.task)
            else d.travel_block_ratio
        )
        if blocking > 0 and blocking >= ratio * power:
            return Reason.BLOCKED
    if threat > d.clearly_weaker_ratio * power:
        return Reason.NO_OPTION
    return Reason.CLEAR


# Cached because the generator assesses tens of thousands of situations against the same few doctrines.
@functools.cache
def _perturbed(d: Doctrine, step: float) -> tuple[Doctrine, ...]:
    return tuple(
        dataclasses.replace(d, **{f.name: getattr(d, f.name) * factor})
        for f in dataclasses.fields(d)
        for factor in (1 - step, 1 + step)
    )


def assess(
    s: Scenario, d: Doctrine = DOCTRINE, steps: tuple[float, ...] = MARGIN_STEPS
) -> Verdict:
    reason = decide(s, d)
    label = _LABELS[reason]
    if label is None:
        return Verdict(None, reason, 0.0)
    for step in steps:
        if any(_LABELS[decide(s, p)] is not label for p in _perturbed(d, step)):
            return Verdict(label, reason, step)
    return Verdict(label, reason, MARGIN_MAX)
