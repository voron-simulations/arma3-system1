# Context format

`System1_fnc_collectContext` renders a group's situation as four plain sentences, sent as `state` to the decision
service.

```
Task: search and destroy at a point 400 m to the northeast. Group of 8 men: 4 fit, 1 out of ammunition, 1 injured, 2 dead or incapacitated. Known enemies: 2 soldiers 200 m to the west; 4 soldiers 400 m to the east; 5 soldiers 400 m to the west; 1 tank 400 m to the northwest. Cover: building 50 m to the east; forest 150 m to the south.
```

| Sentence | Content |
| --- | --- |
| `Task:` | The group's own task: its first waypoint from the current one on that is not a `system1_maneuver` waypoint, as an action, distance and direction; `Task: none.` without one |
| `Group of` | The units Arma lists in the group, by status as below, zero counts included |
| `Known enemies:` | Known enemies counted by kind, distance and direction, nearest first and separated by `;`; `Known enemies: none.` without any |
| `Cover:` | The nearest `building` and the nearest `forest` within 200 m (`COVER_RADIUS`), building first, separated by `;`; `Cover: none nearby.` without either |

The action is `move to` for a `MOVE` waypoint, `search and destroy at` for `SAD`, and the waypoint type in lower case
followed by `at` for any other.

The group sentence counts each unit once, under the first status that applies, so the four numbers add up to the
group. Arma drops a dead unit from the group a while after it dies, and it leaves the count then.

| Status | Unit |
| --- | --- |
| `dead or incapacitated` | Dead, or incapacitated (`lifeState`) |
| `injured` | Any damage |
| `out of ammunition` | No ammo left (`someAmmo`) |
| `fit` | None of the above |

- Distances are rounded to 50 m; directions are absolute (world) bearings from the leader, snapped to 8 compass
  points (`north` … `northwest`).
- `System1_fnc_findCover` finds the cover, and `cover` moves the group to one of the same results. A building is
  the nearest `House`-class object, terrain or mission-placed, that is alive and has building positions
  (`nearestObjects`, `buildingPos -1`); a forest is the nearest `selectBestPlaces` sample with a `forest` value of at
  least 0.5.
- An enemy's kind is `soldier`, `tank`, `aircraft`, `static weapon`, `vehicle` or `other contact`, plural when
  the count is not 1.
- A context longer than the model accepts gets an `error` callback and no decision that tick; Laya's limit is 4096
  tokens.

## Why plain sentences

In [ablation runs](../guides/model-evaluation.md) over staged situations, Clef Flash chose better from these sentences than from a terse
`TASK … GRP … CONTACTS` form, and worse when the zero counts were left out (`Group of 8 men, all fit.`). With the
current option descriptions, listing the enemies first, one sentence per line, or giving each enemy's bearing
relative to the objective did no better.

## Why the task skips the maneuver

`retreat`, `flank` and `cover` insert a `system1_maneuver` waypoint ahead of the group's own and make it current. Shown that
waypoint, the model judged the maneuver rather than the task it was meant to unblock, answered `continue`, which
cancels the maneuver, and chose it again on the next tick. A repeated choice keeps the maneuver in progress
instead of recomputing it, so it can complete.
