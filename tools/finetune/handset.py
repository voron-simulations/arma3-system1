"""Hand-labelled evaluation situations: tools/ablation.py's 20 and pairs, plus situations they don't cover.

The labels here are judgment calls made by reading DECISION_OPTIONS, not oracle output; where the oracle disagrees,
tests/test_handset.py lists the case so the disagreement stays visible.
"""

from __future__ import annotations

from dataclasses import dataclass

import ablation
from finetune.question import LEGACY, SHIPPED, OptionSet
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


@dataclass(frozen=True)
class HandCase:
    """`label` is the choice with every shipped option offered; `fallback` the choice when `label` is not offered,
    needed only for a label the legacy options lack. Taking an option away that wasn't chosen changes nothing."""

    id: str
    label: str
    note: str
    scenario: Scenario
    fallback: str | None = None

    def __post_init__(self) -> None:
        if self.label not in SHIPPED.names:
            raise ValueError(f"{self.id}: {self.label!r} is not a shipped option")
        if (self.label in LEGACY.names) != (self.fallback is None):
            raise ValueError(
                f"{self.id}: a fallback is needed exactly when the label is not a legacy option"
            )
        if self.fallback is not None and self.fallback not in LEGACY.names:
            raise ValueError(f"{self.id}: fallback {self.fallback!r} is not a legacy option")

    def label_for(self, options: OptionSet) -> str | None:
        """The hand label when `options` are offered; None for a set the case has no judgment for."""
        if self.label in options.names:
            return self.label
        if self.fallback is not None and self.fallback in options.names:
            return self.fallback
        return None


@dataclass(frozen=True)
class HandPair:
    """Two cases that differ in one fact, `fact`, and should be answered differently."""

    a: str
    b: str
    fact: str


def _s(
    task: tuple | None, group: tuple, *contacts: tuple, cover: tuple = ()
) -> Scenario:
    """Compact form: task (waypoint, m, direction) or None, the four counts, contacts (n, kind, m, direction), cover
    (kind, m, direction)."""
    return Scenario(
        None if task is None else Task(Waypoint(task[0]), task[1], Compass(task[2])),
        Group(*group),
        tuple(Contact(n, EnemyKind(k), d, Compass(b)) for n, k, d, b in contacts),
        tuple(Cover(CoverKind(k), d, Compass(b)) for k, d, b in cover),
    )


C, R, F, K = "continue", "retreat", "flank", "cover"
INTACT = (8, 0, 0, 0)

ABLATION_CASES = tuple(
    HandCase(i, expected, note, from_ablation(t, g, cs))
    for i, expected, note, t, g, cs in ablation.SCENARIOS
)
ABLATION_PAIRS = tuple(HandPair(a, b, fact) for a, b, fact in ablation.PAIRS)

# fmt: off
NEW_CASES = tuple(HandCase(*c) for c in [
    # vehicles
    ("v1", C, "1 vehicle 900 m behind", _s(("MOVE", 600, "north"), INTACT, (1, "vehicle", 900, "south"))),
    ("v2", F, "1 vehicle on the route 200 m ahead", _s(("MOVE", 600, "north"), INTACT, (1, "vehicle", 200, "north"))),
    ("v3", R, "3 vehicles 250 m ahead of 6 men", _s(("MOVE", 600, "north"), (6, 0, 0, 0), (3, "vehicle", 250, "north"))),
    ("v4", C, "1 vehicle 400 m off to the side", _s(("MOVE", 600, "north"), INTACT, (1, "vehicle", 400, "east"))),
    # aircraft
    ("a1", R, "2 aircraft over a 4-man team", _s(("SAD", 400, "north"), (4, 0, 0, 0), (2, "aircraft", 300, "north"))),
    ("a3", C, "1 aircraft 2500 m away", _s(("MOVE", 800, "east"), INTACT, (1, "aircraft", 2500, "west"))),
    ("a4", C, "1 aircraft 500 m off, nothing on the ground", _s(("MOVE", 600, "north"), INTACT, (1, "aircraft", 500, "west"))),
    # other contacts
    ("o1", C, "1 unknown contact 700 m off", _s(("MOVE", 600, "north"), (6, 0, 0, 0), (1, "other contact", 700, "west"))),
    ("o2", F, "4 unknown contacts on the route", _s(("MOVE", 800, "north"), INTACT, (4, "other contact", 250, "north"))),
    ("o2t", R, "o2 but tanks", _s(("MOVE", 800, "north"), INTACT, (4, "tank", 250, "north"))),
    ("o3", R, "15 unknown contacts close to 5 men", _s(("SAD", 300, "east"), (5, 0, 0, 0), (15, "other contact", 200, "east"))),
    # no waypoint
    ("n0a", C, "no task, contacts 800 m off", _s(None, INTACT, (3, "soldier", 800, "north"))),
    ("n0b", R, "no task, shattered", _s(None, (1, 1, 1, 5), (3, "soldier", 300, "north"))),
    ("n0c", R, "no task, 2 tanks 300 m off", _s(None, INTACT, (2, "tank", 300, "west"))),
    ("n0d", C, "no task, 1 soldier 200 m off", _s(None, (6, 0, 0, 0), (1, "soldier", 200, "north"))),
    ("n0e", C, "d1 without a task", _s(None, INTACT, (3, "soldier", 150, "north"))),
    # other waypoint types
    ("w1", F, "guard point, route blocked 200 m ahead", _s(("GUARD", 500, "north"), INTACT, (3, "soldier", 200, "north"))),
    ("w2", C, "hold point, contacts 800 m off", _s(("HOLD", 300, "east"), INTACT, (2, "soldier", 800, "east"))),
    ("w3", F, "destroy task, static weapon on objective", _s(("DESTROY", 300, "north"), INTACT, (1, "static weapon", 300, "north"))),
    ("w4", C, "destroy task, 1 soldier on objective", _s(("DESTROY", 400, "south"), INTACT, (1, "soldier", 400, "south"))),
    ("w5", R, "sentry point, half out of ammo, 2 down", _s(("SENTRY", 600, "west"), (2, 4, 0, 2), (3, "soldier", 500, "west"))),
    ("w6", C, "loiter point, 3 soldiers behind", _s(("LOITER", 400, "north"), INTACT, (3, "soldier", 200, "south"))),
    # small groups
    ("s1", C, "lone soldier, contact 900 m off", _s(("MOVE", 400, "north"), (1, 0, 0, 0), (1, "soldier", 900, "east"))),
    ("s2", R, "lone soldier, 3 enemies ahead", _s(("MOVE", 400, "north"), (1, 0, 0, 0), (3, "soldier", 200, "north"))),
    ("s3", F, "3-man team, 2 enemies on objective", _s(("SAD", 300, "north"), (3, 0, 0, 0), (2, "soldier", 300, "north"))),
    ("s3l", C, "s3 but 12 men", _s(("SAD", 300, "north"), (12, 0, 0, 0), (2, "soldier", 300, "north"))),
    ("s4", R, "2 men, one down, one out of ammo", _s(("SAD", 300, "north"), (0, 1, 0, 1), (1, "soldier", 300, "north"))),
    ("s5", C, "3-man team, 1 soldier 600 m off", _s(("MOVE", 500, "east"), (3, 0, 0, 0), (1, "soldier", 600, "east"))),
    ("s5a", R, "s5 but 2 out of ammo", _s(("MOVE", 500, "east"), (1, 2, 0, 0), (1, "soldier", 600, "east"))),
    ("s6", R, "2 men, tank 300 m ahead", _s(("MOVE", 500, "north"), (2, 0, 0, 0), (1, "tank", 300, "north"))),
    # large groups
    ("l1", C, "12 men, 3 enemies on objective", _s(("SAD", 400, "north"), (12, 0, 0, 0), (3, "soldier", 400, "north"))),
    ("l1m", F, "l1 but a move task", _s(("MOVE", 400, "north"), (12, 0, 0, 0), (3, "soldier", 400, "north"))),
    ("l2", F, "12 men, 7 enemies on objective", _s(("SAD", 300, "north"), (12, 0, 0, 0), (7, "soldier", 300, "north"))),
    ("l3", C, "12 men, 4 enemies off to the side", _s(("MOVE", 800, "north"), (12, 0, 0, 0), (4, "soldier", 300, "west"))),
    ("l4", F, "12 men, vehicle and 3 soldiers ahead", _s(("MOVE", 700, "north"), (10, 0, 2, 0),
                                                       (1, "vehicle", 250, "north"), (3, "soldier", 250, "north"))),
    ("l5", R, "12 men with losses, tank and 6 soldiers ahead", _s(("MOVE", 700, "north"), (5, 1, 2, 4),
                                                                (1, "tank", 300, "north"), (6, "soldier", 300, "north"))),
    # enemies behind or aside
    ("h1w", C, "h1 but 2 soldiers", _s(("MOVE", 600, "north"), INTACT, (2, "soldier", 300, "east"))),
    ("b1", C, "4 soldiers 250 m behind-right", _s(("MOVE", 600, "north"), INTACT, (4, "soldier", 250, "southeast"))),
    ("b2", C, "2 soldiers off to the side of a search", _s(("SAD", 400, "east"), INTACT, (2, "soldier", 200, "north"))),
    ("b3", R, "2 tanks 300 m behind", _s(("MOVE", 600, "north"), INTACT, (2, "tank", 300, "south"))),
    ("b4", F, "3 soldiers 150 m ahead-right", _s(("MOVE", 600, "north"), INTACT, (3, "soldier", 150, "northeast"))),
    ("b4s", C, "b4 but behind-right", _s(("MOVE", 600, "north"), INTACT, (3, "soldier", 150, "southeast"))),
    ("x2", C, "1 tank 300 m behind, moving away", _s(("MOVE", 600, "north"), INTACT, (1, "tank", 300, "south"))),
    # mixed forces
    ("m1", F, "static weapon on objective, soldiers far off", _s(("SAD", 300, "north"), INTACT,
                                                               (1, "static weapon", 300, "north"), (3, "soldier", 800, "west"))),
    ("m2", R, "tank and 6 soldiers ahead", _s(("MOVE", 500, "north"), INTACT, (1, "tank", 200, "north"), (6, "soldier", 250, "north"))),
    ("m3", C, "1 soldier ahead, 2 far behind", _s(("MOVE", 700, "east"), INTACT, (1, "soldier", 300, "east"), (2, "soldier", 900, "south"))),
    ("m4", F, "2 soldiers ahead, vehicle far off", _s(("MOVE", 600, "north"), (7, 0, 1, 0),
                                                    (2, "soldier", 200, "north"), (1, "vehicle", 900, "west"))),
    # injured-heavy groups
    ("i1", C, "5 of 8 injured, contacts far", _s(("MOVE", 500, "north"), (3, 0, 5, 0), (2, "soldier", 800, "north"))),
    ("i2", R, "4 injured, 3 down, 1 fit", _s(("SAD", 300, "north"), (1, 0, 4, 3), (3, "soldier", 300, "north"))),
    ("i3", F, "half injured, route blocked", _s(("MOVE", 600, "north"), (4, 0, 4, 0), (3, "soldier", 200, "north"))),
    ("i3c", R, "i3 but 3 down", _s(("MOVE", 600, "north"), (2, 0, 3, 3), (3, "soldier", 200, "north"))),
    # static weapons
    ("st1", C, "static weapon behind", _s(("MOVE", 600, "north"), INTACT, (1, "static weapon", 300, "south"))),
    ("st2", F, "static weapon 400 m ahead of 6 men", _s(("MOVE", 800, "east"), (6, 0, 0, 0), (1, "static weapon", 400, "east"))),
    ("st2s", C, "st2 but a soldier", _s(("MOVE", 800, "east"), (6, 0, 0, 0), (1, "soldier", 400, "east"))),
    # on the waypoint: 0 or 50 m, the task's bearing is noise
    ("oo1", C, "holding its point, 2 soldiers 300 m off", _s(("HOLD", 0, "north"), INTACT, (2, "soldier", 300, "east"))),
    ("oo2", F, "guarding its point, static weapon 100 m off", _s(("GUARD", 0, "north"), INTACT, (1, "static weapon", 100, "west"))),
    ("oo2s", C, "oo2 but a soldier", _s(("GUARD", 0, "north"), INTACT, (1, "soldier", 100, "west"))),
    ("oo3", F, "arrived at search point, 5 soldiers there", _s(("SAD", 50, "east"), INTACT, (5, "soldier", 100, "south"))),
    ("oo3w", C, "oo3 but 2 soldiers", _s(("SAD", 50, "east"), INTACT, (2, "soldier", 100, "south"))),
    ("oo4", C, "searching its point, 1 soldier 50 m off", _s(("SAD", 0, "north"), INTACT, (1, "soldier", 50, "west"))),
    ("oo5", R, "sentry point, 2 tanks 400 m off", _s(("SENTRY", 0, "north"), (6, 0, 0, 0), (2, "tank", 400, "south"))),
    ("oo6", R, "loitering, shattered", _s(("LOITER", 50, "north"), (2, 2, 1, 3), (2, "soldier", 300, "east"))),
    ("oo7", C, "arrived at move point, 3 soldiers 100 m behind", _s(("MOVE", 0, "north"), INTACT, (3, "soldier", 100, "south"))),
    ("oo8", C, "holding, 4 soldiers 400 m off", _s(("HOLD", 0, "north"), INTACT, (4, "soldier", 400, "north"))),
    ("oo9", F, "holding with losses, 4 soldiers in the position", _s(("HOLD", 0, "north"), (5, 1, 1, 1), (4, "soldier", 50, "southwest"))),
])
# Cover: judged by reading the four descriptions, not by asking the oracle. Most are an existing case plus cover, so
# each pairs with it; the fallback is the answer when cover is not offered.
COVER_CASES = tuple(HandCase(*c) for c in [
    ("cv1", K, "4 men, 10 soldiers 300 m ahead, house 100 m behind",
     _s(("MOVE", 600, "north"), (4, 0, 0, 0), (10, "soldier", 300, "north"), cover=(("building", 100, "south"),)), R),
    ("cv1n", R, "cv1 without cover", _s(("MOVE", 600, "north"), (4, 0, 0, 0), (10, "soldier", 300, "north"))),
    ("cv2", K, "t2 with a house 50 m to the side",
     _s(("MOVE", 600, "north"), INTACT, (2, "tank", 200, "north"), cover=(("building", 50, "east"),)), R),
    ("cv3", R, "2 tanks 100 m ahead, the only house 150 m ahead, past them",
     _s(("MOVE", 600, "north"), INTACT, (2, "tank", 100, "north"), cover=(("building", 150, "north"),))),
    ("cv3a", K, "cv3 but the house 150 m behind",
     _s(("MOVE", 600, "north"), INTACT, (2, "tank", 100, "north"), cover=(("building", 150, "south"),)), R),
    ("cv4", R, "shattered, 20 soldiers 300 m off, house 50 m away",
     _s(("MOVE", 600, "north"), (1, 0, 2, 5), (20, "soldier", 300, "east"), cover=(("building", 50, "west"),))),
    ("cv4i", K, "cv4 but intact",
     _s(("MOVE", 600, "north"), INTACT, (20, "soldier", 300, "east"), cover=(("building", 50, "west"),)), R),
    ("cv5", K, "a1 with a forest 100 m off",
     _s(("SAD", 400, "north"), (4, 0, 0, 0), (2, "aircraft", 300, "north"), cover=(("forest", 100, "west"),)), R),
    ("cv6", K, "a4 with a forest 50 m off: rifles can't fight the aircraft, hiding can",
     _s(("MOVE", 600, "north"), INTACT, (1, "aircraft", 500, "west"), cover=(("forest", 50, "south"),)), C),
    ("cv7", C, "c1 with a house 50 m off: nothing to hide from",
     _s(("MOVE", 800, "east"), INTACT, (4, "soldier", 900, "west"), cover=(("building", 50, "north"),))),
    ("cv8", F, "d1 with a house 100 m off: a comparable force is gone round, not hidden from",
     _s(("MOVE", 600, "north"), INTACT, (3, "soldier", 150, "north"), cover=(("building", 100, "east"),))),
    ("cv9", R, "a2 with a house 100 m off: out of ammunition, cover doesn't help",
     _s(("MOVE", 600, "north"), (0, 8, 0, 0), (4, "soldier", 300, "east"), cover=(("building", 100, "west"),))),
    ("cv10", R, "cv5 but the forest 200 m off: too far to reach under the aircraft",
     _s(("SAD", 400, "north"), (4, 0, 0, 0), (2, "aircraft", 300, "north"), cover=(("forest", 200, "west"),))),
    ("cv11", K, "n0c with a house 50 m off",
     _s(None, INTACT, (2, "tank", 300, "west"), cover=(("building", 50, "east"),)), R),
    ("cv12", K, "oo5 with a forest 100 m off",
     _s(("SENTRY", 0, "north"), (6, 0, 0, 0), (2, "tank", 400, "south"), cover=(("forest", 100, "north"),)), R),
    ("cv14", K, "4 men, 12 soldiers 250 m ahead, house 50 m behind",
     _s(("MOVE", 600, "north"), (4, 0, 0, 0), (12, "soldier", 250, "north"), cover=(("building", 50, "south"),)), R),
    ("cv13", K, "house and forest both near, tank 300 m off",
     _s(("SAD", 500, "east"), (6, 0, 1, 0), (1, "tank", 300, "east"),
        cover=(("building", 150, "west"), ("forest", 50, "north"))), R),
])
NEW_PAIRS = tuple(HandPair(*p) for p in [
    ("o2", "o2t", "enemy kind"),
    ("l1", "l1m", "task type"),
    ("d1", "n0e", "task none"),
    ("b4", "b4s", "direction"),
    ("s3", "s3l", "group size"),
    ("i3", "i3c", "casualties"),
    ("st2", "st2s", "static weapon"),
    ("s5", "s5a", "ammo"),
    ("oo2", "oo2s", "static weapon on the point"),
    ("oo3", "oo3w", "enemy count on the point"),
    ("cv1", "cv1n", "cover"),
    ("t2", "cv2", "cover"),
    ("cv3a", "cv3", "cover past the enemy"),
    ("cv4i", "cv4", "casualties with cover"),
    ("a1", "cv5", "cover"),
    ("a4", "cv6", "cover"),
    ("cv5", "cv10", "cover distance"),
    ("n0c", "cv11", "cover"),
    ("oo5", "cv12", "cover"),
])
# fmt: on

CASES = ABLATION_CASES + NEW_CASES + COVER_CASES
PAIRS = ABLATION_PAIRS + NEW_PAIRS
