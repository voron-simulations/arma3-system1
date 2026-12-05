# Context format

`System1_fnc_collectContext` renders a group's situation into the text sent as `state` to the decision service.

```
TASK SAD 400m northeast. GRP 4 OK, 1 NO AMMO, 1 INJURED, 2 CAS. CONTACTS 2 inf 200m west, 1 armor 400m northwest, 4 inf 400m east, 5 inf 400m west.
```

| Part | Content |
| --- | --- |
| `TASK` | Current waypoint type, distance and direction; `TASK none.` without a waypoint |
| `GRP` | Units by status, as below |
| `CONTACTS` | Known enemies counted by category, distance and direction, as `count category distance direction`, nearest first; `CONTACTS none.` without any |

`GRP` counts each unit once, under the first status that applies, so the four numbers add up to the units Arma
lists in the group. Arma drops a dead unit from the group a while after it dies, and it leaves `CAS` then.

| Status | Unit |
| --- | --- |
| `CAS` | Dead, or incapacitated (`lifeState`) |
| `INJURED` | Any damage |
| `NO AMMO` | No ammo left (`someAmmo`) |
| `OK` | None of the above |

- Distances are rounded to 50 m; directions are absolute (world) bearings from the leader, snapped to 8 compass
  points (`north` … `northwest`).
- A context over the model's 4096-token limit gets an `error` callback and no decision that tick.
- `category` is one of `inf`, `armor`, `air`, `static`, `veh`, `other`.
