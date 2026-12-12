#include "..\script_component.hpp"
#include "common.hpp"

["quiet group", {
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin, _origin vectorAdd [0, -5, 0]]] call system1_tests_fnc_spawn;
    private _text = _group call System1_fnc_collectContext;
    [_group] call system1_tests_fnc_delete;

    [_text, "Task: none. Group of 2 men: 2 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: none. Cover: none nearby."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["group in contact", {
    private _origin = call system1_tests_fnc_origin;
    private _positions = [[0, 0, 0], [3, -5, 0], [-3, -5, 0], [6, -10, 0], [-6, -10, 0]] apply { _origin vectorAdd _x };
    private _group = [west, "B_Soldier_F", _positions] call system1_tests_fnc_spawn;
    (units _group) params ["_leader", "_noAmmo", "_injured", "_down", "_dead"];
    // The injured unit has no ammo either: it counts as injured all the same.
    { removeAllWeapons _x } forEach [_noAmmo, _injured];
    _injured setDamage 0.3;
    _down setUnconscious true;
    _dead setDamage 1;

    // 410 m rounds to 400 m; 45 degrees is northeast.
    private _wp = _group addWaypoint [_leader getPos [410, 45], 0];
    _wp setWaypointType "SAD";
    _group setCurrentWaypoint _wp;

    // Listed out of distance order, and off the 50 m and compass grid, to exercise sorting and rounding;
    // the two to the north round alike and share a bucket.
    // All within 500 m: reveal has no effect beyond that on the test world.
    private _enemyPositions = [[460, 300], [160, 10], [260, 90], [140, 350]] apply { _leader getPos _x };
    private _enemies = [east, "O_Soldier_F", _enemyPositions] call system1_tests_fnc_spawn;
    { _leader reveal [_x, 4] } forEach units _enemies;
    sleep 1;

    private _text = _group call System1_fnc_collectContext;
    [_group, _enemies] call system1_tests_fnc_delete;

    [_text, "Task: search and destroy at a point 400 m to the northeast. Group of 5 men: 1 fit, 1 out of ammunition, 1 injured, 2 dead or incapacitated. Known enemies: 2 soldiers 150 m to the north; 1 soldier 250 m to the east; 1 soldier 450 m to the northwest. Cover: none nearby."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

// Staged as fnc_applyDecision leaves a group: the maneuver inserted before its own waypoint and made current.
["group mid-maneuver shows its own task", {
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin]] call system1_tests_fnc_spawn;
    private _leader = leader _group;
    private _own = _group addWaypoint [_leader getPos [410, 45], 0];
    _own setWaypointType "SAD";
    _group setCurrentWaypoint _own;
    private _maneuver = _group addWaypoint [_leader getPos [150, 270], 0, currentWaypoint _group, MANEUVER_WP_NAME];
    _group setCurrentWaypoint _maneuver;

    private _text = _group call System1_fnc_collectContext;
    private _current = waypointName [_group, currentWaypoint _group];
    [_group] call system1_tests_fnc_delete;

    // Guards the staging: without the maneuver current, the test would pass on the old code too.
    [_current, MANEUVER_WP_NAME] call hemtt_fnc_assertEq;
    [_text, "Task: search and destroy at a point 400 m to the northeast. Group of 1 man: 1 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: none. Cover: none nearby."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["group with only a maneuver has no task", {
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin]] call system1_tests_fnc_spawn;
    private _maneuver = _group addWaypoint [(leader _group) getPos [150, 270], 0, currentWaypoint _group, MANEUVER_WP_NAME];
    _group setCurrentWaypoint _maneuver;

    private _text = _group call System1_fnc_collectContext;
    [_group] call system1_tests_fnc_delete;

    [_text, "Task: none. Group of 1 man: 1 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: none. Cover: none nearby."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["nearest building is listed as cover", {
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin]] call system1_tests_fnc_spawn;
    private _leader = leader _group;
    // 110 m rounds to 100 m; only the nearer of the two is listed.
    private _near = [_leader getPos [110, 90]] call system1_tests_fnc_building;
    private _far = [_leader getPos [160, 0]] call system1_tests_fnc_building;

    private _positions = count (_near buildingPos -1);
    private _text = _group call System1_fnc_collectContext;
    { deleteVehicle _x } forEach [_near, _far];
    [_group] call system1_tests_fnc_delete;

    // Guards the staging: a house without positions inside would not count as cover.
    [_positions > 0, "the test house has no building positions"] call hemtt_fnc_assert;
    [_text, "Task: none. Group of 1 man: 1 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: none. Cover: building 100 m to the east."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["building beyond the cover radius is not listed", {
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin]] call system1_tests_fnc_spawn;
    private _house = [(leader _group) getPos [COVER_RADIUS + 30, 180]] call system1_tests_fnc_building;

    private _text = _group call System1_fnc_collectContext;
    deleteVehicle _house;
    [_group] call system1_tests_fnc_delete;

    [_text, "Task: none. Group of 1 man: 1 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: none. Cover: none nearby."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;
