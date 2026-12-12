"""A group's situation as fnc_collectContext sees it, validated so that only states SQF can emit are representable."""

from __future__ import annotations

import enum
from dataclasses import dataclass

import sqf_mirror


class Compass(enum.Enum):
    NORTH = "north"
    NORTHEAST = "northeast"
    EAST = "east"
    SOUTHEAST = "southeast"
    SOUTH = "south"
    SOUTHWEST = "southwest"
    WEST = "west"
    NORTHWEST = "northwest"

    @property
    def degrees(self) -> int:
        return _DEGREES[self]


# A lookup, not list(Compass).index: the oracle asks for it millions of times while generating data.
_DEGREES = {c: 45 * i for i, c in enumerate(Compass)}


class EnemyKind(enum.Enum):
    """fnc_collectContext's kinds; the value is its singular noun."""

    SOLDIER = "soldier"
    TANK = "tank"
    AIRCRAFT = "aircraft"
    STATIC_WEAPON = "static weapon"
    VEHICLE = "vehicle"
    OTHER = "other contact"


class CoverKind(enum.Enum):
    """fnc_findCover's kinds, in the order it lists them."""

    BUILDING = "building"
    FOREST = "forest"


class Waypoint(enum.Enum):
    """Waypoint types a group's current waypoint can have; MOVE and SAD have their own wording, the rest share one."""

    MOVE = "MOVE"
    SAD = "SAD"
    DESTROY = "DESTROY"
    GUARD = "GUARD"
    HOLD = "HOLD"
    SENTRY = "SENTRY"
    LOITER = "LOITER"
    SUPPORT = "SUPPORT"
    GETOUT = "GETOUT"


# fnc_collectContext rounds every distance to this, so other values can't occur.
DISTANCE_STEP = 50


def _check_distance(distance: int) -> None:
    if not isinstance(distance, int) or distance < 0 or distance % DISTANCE_STEP:
        raise ValueError(
            f"distance must be a non-negative multiple of {DISTANCE_STEP}, got {distance!r}"
        )


@dataclass(frozen=True)
class Task:
    waypoint: Waypoint
    distance: int
    direction: Compass

    def __post_init__(self) -> None:
        _check_distance(self.distance)


@dataclass(frozen=True)
class Group:
    """Each unit counts once, under the first status that applies, as in fnc_collectContext."""

    fit: int
    no_ammo: int = 0
    injured: int = 0
    down: int = 0

    def __post_init__(self) -> None:
        counts = (self.fit, self.no_ammo, self.injured, self.down)
        if any(not isinstance(n, int) or n < 0 for n in counts):
            raise ValueError(
                f"status counts must be non-negative integers, got {counts}"
            )
        # The loop stops once the whole group is dead, and Arma removes empty groups.
        if self.size == 0:
            raise ValueError("a group has at least one unit")

    @property
    def size(self) -> int:
        return self.fit + self.no_ammo + self.injured + self.down


@dataclass(frozen=True)
class Contact:
    """One bucket of fnc_collectContext: contacts of one kind at one rounded distance and compass point."""

    count: int
    kind: EnemyKind
    distance: int
    direction: Compass

    def __post_init__(self) -> None:
        if not isinstance(self.count, int) or self.count < 1:
            raise ValueError(
                f"a contact bucket holds at least one enemy, got {self.count!r}"
            )
        _check_distance(self.distance)

    @property
    def bucket(self) -> tuple:
        return (self.distance, self.kind, self.direction)


@dataclass(frozen=True)
class Cover:
    """The nearest cover of one kind, as fnc_findCover finds it."""

    kind: CoverKind
    distance: int
    direction: Compass

    def __post_init__(self) -> None:
        _check_distance(self.distance)
        if self.distance > sqf_mirror.COVER_RADIUS:
            raise ValueError(
                f"fnc_findCover looks no farther than {sqf_mirror.COVER_RADIUS} m, got {self.distance}"
            )


_COVER_ORDER = {k: i for i, k in enumerate(CoverKind)}


def _sqf_order(c: Contact) -> tuple:
    return sqf_mirror.contact_key(c.distance, c.kind.value, c.direction.value)


@dataclass(frozen=True)
class Scenario:
    """`contacts` is stored in fnc_collectContext's order and `cover` in fnc_findCover's, so equal situations
    compare and hash equal."""

    task: Task | None
    group: Group
    contacts: tuple[Contact, ...] = ()
    cover: tuple[Cover, ...] = ()

    def __post_init__(self) -> None:
        buckets = [c.bucket for c in self.contacts]
        # SQF merges such contacts into one bucket, so two can't reach the text.
        if len(set(buckets)) != len(buckets):
            raise ValueError(
                "contacts of one kind at one distance and direction must be one bucket"
            )
        # fnc_findCover reports only the nearest cover of each kind.
        if len({c.kind for c in self.cover}) != len(self.cover):
            raise ValueError("at most one cover of each kind")
        object.__setattr__(
            self, "contacts", tuple(sorted(self.contacts, key=_sqf_order))
        )
        object.__setattr__(
            self, "cover", tuple(sorted(self.cover, key=lambda c: _COVER_ORDER[c.kind]))
        )

    def render(self) -> str:
        """The state text exactly as fnc_collectContext renders it."""
        task = (
            (self.task.waypoint.value, self.task.distance, self.task.direction.value)
            if self.task
            else None
        )
        group = (
            self.group.fit,
            self.group.no_ammo,
            self.group.injured,
            self.group.down,
        )
        contacts = [
            (c.count, c.kind.value, c.distance, c.direction.value)
            for c in self.contacts
        ]
        cover = [(c.kind.value, c.distance, c.direction.value) for c in self.cover]
        return sqf_mirror.state_text(task, group, contacts, cover)

    def to_json(self) -> dict:
        return {
            "task": (
                None
                if self.task is None
                else {
                    "waypoint": self.task.waypoint.value,
                    "distance": self.task.distance,
                    "direction": self.task.direction.value,
                }
            ),
            "group": [
                self.group.fit,
                self.group.no_ammo,
                self.group.injured,
                self.group.down,
            ],
            "contacts": [
                [c.count, c.kind.value, c.distance, c.direction.value]
                for c in self.contacts
            ],
            "cover": [[c.kind.value, c.distance, c.direction.value] for c in self.cover],
        }

    @staticmethod
    def from_json(d: dict) -> Scenario:
        t = d["task"]
        task = (
            None
            if t is None
            else Task(Waypoint(t["waypoint"]), t["distance"], Compass(t["direction"]))
        )
        contacts = tuple(
            Contact(n, EnemyKind(k), dist, Compass(b))
            for n, k, dist, b in d["contacts"]
        )
        cover = tuple(Cover(CoverKind(k), dist, Compass(b)) for k, dist, b in d["cover"])
        return Scenario(task, Group(*d["group"]), contacts, cover)


# tools/ablation.py's shorthand for the kinds its scenarios use.
ABLATION_KINDS = {
    "inf": EnemyKind.SOLDIER,
    "armor": EnemyKind.TANK,
    "static": EnemyKind.STATIC_WEAPON,
}


def from_ablation(task: tuple, group: tuple, contacts: list) -> Scenario:
    """A scenario from tools/ablation.py's tuples: (type, m, direction), the four counts, (n, kind, m, direction)."""
    return Scenario(
        Task(Waypoint(task[0]), task[1], Compass(task[2])),
        Group(*group),
        tuple(Contact(n, ABLATION_KINDS[k], d, Compass(b)) for n, k, d, b in contacts),
    )
