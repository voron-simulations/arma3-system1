# Context format

`System1_fnc_collectContext` renders a group's situation into the text sent as `state` to the decision service.

```
TASK SAD 400m northeast. GRP 6/8 alive, 1 wnd, hp 85%. CAS 2. AMMO 45%. CONTACTS inf 150m north, inf 200m north, armor 400m northwest (+3 more).
```

| Part | Content |
| --- | --- |
| `TASK` | Current waypoint type, distance and direction; `TASK none.` without a waypoint |
| `GRP` | Alive / size when the loop started, units with any damage, mean health of the alive units |
| `CAS` | Dead plus incapacitated units |
| `AMMO` | Current rounds as a percentage of the rounds when the loop started |
| `CONTACTS` | Known enemies as `category distance direction`; `CONTACTS none.` without any |

- Distances are rounded to 50 m; directions are absolute (world) bearings from the leader, snapped to 8 compass
  points (`north` … `northwest`).
- Contacts are sorted by distance and capped at `system1_maxContacts`; the rest are counted as `(+K more)`.
- `category` is one of `inf`, `armor`, `air`, `static`, `veh`, `other`.
