#include "..\script_component.hpp"
#include "common.hpp"

// End to end, one test per option: a staged situation -> fnc_collectContext -> decide -> decision service ->
// ExtensionCallback -> fnc_applyDecision, then the waypoint the group was given.
// Needs a decision service that answers these situations correctly at system1_endpoint: a fine-tuned checkpoint
// served with `tools/finetune/run.sh serve <checkpoint>` (docs/guides/fine-tuning.md). Offered every option, the
// stock Laya checkpoint answers cover to almost anything, so a failure with it says little. Each test asserts the
// state text first, then the choice, then the waypoint, so a failure shows whether the staging, the model or the
// action is at fault. The service-free decision tests are in applyDecision.sqf.

// Registers the group as fnc_makeDecisions would, asks once with its real state and waits until fnc_applyDecision
// has acted on the answer. Returns [state, choice, probabilities].
system1_tests_fnc_ask = {
    params ["_id", "_group"];
    GVAR(groups) set [_id, _group];
    system1_tests_answers = [];
    private _handler = addMissionEventHandler ["ExtensionCallback", {
        params ["_name", "_function", "_data"];
        if (_name == "system1") then { system1_tests_answers pushBack [_function, parseSimpleArray _data] };
    }];
    _group setVariable [QGVAR(inFlight), true];
    private _state = _group call System1_fnc_collectContext;
    private _result = ["decide", [GVARMAIN(endpoint), GVARMAIN(model), _id, _state, DECISION_INSTRUCTIONS, DECISION_OPTIONS]] call System1_fnc_call;
    if (_result isNotEqualTo "OK") then { _group setVariable [QGVAR(inFlight), false] };
    private _index = -1;
    // fnc_applyDecision clears the in-flight flag once it has acted, after both handlers have run.
    waitUntil {
        _index = system1_tests_answers findIf { (_x select 1 select 0) == _id };
        (_index >= 0 && { !(_group getVariable [QGVAR(inFlight), false]) }) || { _result isNotEqualTo "OK" }
    };
    removeMissionEventHandler ["ExtensionCallback", _handler];
    if (_index < 0) exitWith { [_state, "", _result] };
    (system1_tests_answers select _index) params ["_function", "_data"];
    if (_function != "decision") exitWith { [_state, "", _data] };
    [_state, _data select 1, _data select 2]
};

// A group of `_size` men around `_origin` with its own MOVE waypoint 600 m to the north.
system1_tests_fnc_stageGroup = {
    params ["_origin", "_size"];
    private _group = [west, "B_Soldier_F", [_origin, _size] call system1_tests_fnc_line] call system1_tests_fnc_spawn;
    private _leader = leader _group;
    private _own = _group addWaypoint [_leader getPos [600, 0], 0];
    _own setWaypointType "MOVE";
    _group setCurrentWaypoint _own;
    _group
};

// `_count` soldiers known to the group, standing together at `_distance` m and `_bearing` from its leader.
system1_tests_fnc_stageEnemies = {
    params ["_group", "_count", "_distance", "_bearing"];
    private _leader = leader _group;
    private _enemies = [east, "O_Soldier_F", [_leader getPos [_distance, _bearing], _count] call system1_tests_fnc_line] call system1_tests_fnc_spawn;
    // Within 500 m: reveal has no effect beyond that on the test world.
    { _leader reveal [_x, 4] } forEach units _enemies;
    sleep 1;
    _enemies
};

system1_tests_fnc_bearingOff = {
    params ["_a", "_b"];
    abs (((_a - _b) + 540) % 360 - 180)
};

// Hand case h1w: 2 soldiers off to the side of the route are no reason to leave it.
["continue: intact group, enemies off to the side", {
    private _id = 900201;
    private _group = [call system1_tests_fnc_origin, 8] call system1_tests_fnc_stageGroup;
    private _enemies = [_group, 2, 300, 90] call system1_tests_fnc_stageEnemies;

    ([_id, _group] call system1_tests_fnc_ask) params ["_state", "_choice", "_probabilities"];
    private _maneuvers = count ((waypoints _group) select { waypointName _x == MANEUVER_WP_NAME });
    private _current = waypointType [_group, currentWaypoint _group];
    GVAR(groups) deleteAt _id;
    [_group, _enemies] call system1_tests_fnc_delete;

    [_state, "Task: move to a point 600 m to the north. Group of 8 men: 8 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: 2 soldiers 300 m to the east. Cover: none nearby."] call hemtt_fnc_assertEq;
    [_choice, "continue", str _probabilities] call hemtt_fnc_assertEq;
    [_maneuvers, 0] call hemtt_fnc_assertEq;
    [_current, "MOVE"] call hemtt_fnc_assertEq;
}, 60] call hemtt_fnc_test;

// Hand case a2: a group out of ammunition withdraws, straight away from the enemies.
["retreat: group out of ammunition", {
    private _id = 900202;
    private _group = [call system1_tests_fnc_origin, 8] call system1_tests_fnc_stageGroup;
    { removeAllWeapons _x } forEach units _group;
    private _enemies = [_group, 4, 300, 90] call system1_tests_fnc_stageEnemies;
    private _leader = leader _group;
    private _from = getPosATL _leader;

    ([_id, _group] call system1_tests_fnc_ask) params ["_state", "_choice", "_probabilities"];
    private _target = waypointPosition [_group, currentWaypoint _group];
    private _name = waypointName [_group, currentWaypoint _group];
    private _kind = _group getVariable [QGVAR(maneuver), ""];
    GVAR(groups) deleteAt _id;
    [_group, _enemies] call system1_tests_fnc_delete;

    [_state, "Task: move to a point 600 m to the north. Group of 8 men: 0 fit, 8 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: 4 soldiers 300 m to the east. Cover: none nearby."] call hemtt_fnc_assertEq;
    [_choice, "retreat", str _probabilities] call hemtt_fnc_assertEq;
    [_name, MANEUVER_WP_NAME] call hemtt_fnc_assertEq;
    [_kind, "retreat"] call hemtt_fnc_assertEq;
    // Due west, RETREAT_DISTANCE away; the enemy line's few metres of spread move the bearing by a degree or so.
    [[_from getDir _target, 270] call system1_tests_fnc_bearingOff < 5, str _target] call hemtt_fnc_assert;
    [abs ((_from distance2D _target) - RETREAT_DISTANCE) < 5, str _target] call hemtt_fnc_assert;
}, 60] call hemtt_fnc_test;

// Hand case f2/d1: 3 soldiers 150 m up the route block it; the group goes round their side.
["flank: route blocked close ahead", {
    private _id = 900203;
    private _group = [call system1_tests_fnc_origin, 8] call system1_tests_fnc_stageGroup;
    private _enemies = [_group, 3, 150, 0] call system1_tests_fnc_stageEnemies;
    private _from = getPosATL leader _group;

    ([_id, _group] call system1_tests_fnc_ask) params ["_state", "_choice", "_probabilities"];
    private _target = waypointPosition [_group, currentWaypoint _group];
    private _name = waypointName [_group, currentWaypoint _group];
    private _kind = _group getVariable [QGVAR(maneuver), ""];
    GVAR(groups) deleteAt _id;
    [_group, _enemies] call system1_tests_fnc_delete;

    [_state, "Task: move to a point 600 m to the north. Group of 8 men: 8 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: 3 soldiers 150 m to the north. Cover: none nearby."] call hemtt_fnc_assertEq;
    [_choice, "flank", str _probabilities] call hemtt_fnc_assertEq;
    [_name, MANEUVER_WP_NAME] call hemtt_fnc_assertEq;
    [_kind, "flank"] call hemtt_fnc_assertEq;
    // FLANK_SIDE_DISTANCE to one side, then FLANK_FORWARD_DISTANCE toward the enemies: about 72 degrees off north.
    private _off = [_from getDir _target, 0] call system1_tests_fnc_bearingOff;
    [_off > 60 && _off < 85, str _off] call hemtt_fnc_assert;
    [abs ((_from distance2D _target) - sqrt (FLANK_SIDE_DISTANCE ^ 2 + FLANK_FORWARD_DISTANCE ^ 2)) < 5, str _target] call hemtt_fnc_assert;
}, 60] call hemtt_fnc_test;

// Hand case cv14: 4 men cannot fight 12 soldiers in the open, and a house stands close by, away from them.
// The test world has no buildings or forest of its own, so the house is created; forest cover is not tested here.
["cover: outgunned group with a house nearby", {
    private _id = 900204;
    private _group = [call system1_tests_fnc_origin, 4] call system1_tests_fnc_stageGroup;
    private _leader = leader _group;
    private _house = [_leader getPos [50, 180]] call system1_tests_fnc_building;
    private _enemies = [_group, 12, 250, 0] call system1_tests_fnc_stageEnemies;

    ([_id, _group] call system1_tests_fnc_ask) params ["_state", "_choice", "_probabilities"];
    private _target = waypointPosition [_group, currentWaypoint _group];
    private _name = waypointName [_group, currentWaypoint _group];
    private _kind = _group getVariable [QGVAR(maneuver), ""];
    private _offset = _target distance2D _house;
    GVAR(groups) deleteAt _id;
    deleteVehicle _house;
    [_group, _enemies] call system1_tests_fnc_delete;

    [_state, "Task: move to a point 600 m to the north. Group of 4 men: 4 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: 12 soldiers 250 m to the north. Cover: building 50 m to the south."] call hemtt_fnc_assertEq;
    [_choice, "cover", str _probabilities] call hemtt_fnc_assertEq;
    [_name, MANEUVER_WP_NAME] call hemtt_fnc_assertEq;
    [_kind, "cover"] call hemtt_fnc_assertEq;
    [_offset < 1, str _offset] call hemtt_fnc_assert;
}, 60] call hemtt_fnc_test;
