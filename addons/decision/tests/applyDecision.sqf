#include "..\script_component.hpp"
#include "common.hpp"

// Decisions are applied directly, as fnc_callback would on an answer, so no decision service is needed.

// A group with its own SAD waypoint and a known enemy to the north, registered under _id as fnc_makeDecisions would.
system1_tests_fnc_stageDecision = {
    params ["_id", ["_enemyDistance", 200]];
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin]] call system1_tests_fnc_spawn;
    private _leader = leader _group;
    private _own = _group addWaypoint [_leader getPos [410, 45], 0];
    _own setWaypointType "SAD";
    _group setCurrentWaypoint _own;
    // Within 500 m: reveal has no effect beyond that on the test world.
    private _enemies = [east, "O_Soldier_F", [_leader getPos [_enemyDistance, 0]]] call system1_tests_fnc_spawn;
    { _leader reveal [_x, 4] } forEach units _enemies;
    sleep 1;
    GVAR(groups) set [_id, _group];
    [_group, _enemies]
};

system1_tests_fnc_decide = {
    params ["_id", "_choice"];
    [_id, _choice, [], 0] call System1_fnc_applyDecision;
};

system1_tests_fnc_maneuvers = {
    (waypoints _this) select { waypointName _x == MANEUVER_WP_NAME }
};

// Marks the maneuver waypoints, so that one deleted and added again shows up without the mark.
system1_tests_fnc_mark = {
    { _x setWaypointDescription "first" } forEach (_this call system1_tests_fnc_maneuvers);
};

system1_tests_fnc_unstage = {
    params ["_id", "_groups"];
    GVAR(groups) deleteAt _id;
    _groups call system1_tests_fnc_delete;
};

["repeated maneuver is kept", {
    private _id = 900101;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    [_id, "flank"] call system1_tests_fnc_decide;
    _group call system1_tests_fnc_mark;
    [_id, "flank"] call system1_tests_fnc_decide;

    private _descriptions = (_group call system1_tests_fnc_maneuvers) apply { waypointDescription _x };
    private _current = waypointName [_group, currentWaypoint _group];
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_descriptions, ["first"]] call hemtt_fnc_assertEq;
    [_current, MANEUVER_WP_NAME] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["different maneuver replaces the one in progress", {
    private _id = 900102;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    [_id, "flank"] call system1_tests_fnc_decide;
    _group call system1_tests_fnc_mark;
    [_id, "retreat"] call system1_tests_fnc_decide;

    private _maneuvers = _group call system1_tests_fnc_maneuvers;
    private _descriptions = _maneuvers apply { waypointDescription _x };
    private _behaviours = _maneuvers apply { waypointBehaviour _x };
    private _kind = _group getVariable [QGVAR(maneuver), ""];
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_descriptions, [""]] call hemtt_fnc_assertEq;
    [_behaviours, ["AWARE"]] call hemtt_fnc_assertEq;
    [_kind, "retreat"] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["continue cancels the maneuver", {
    private _id = 900103;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    [_id, "flank"] call system1_tests_fnc_decide;
    [_id, "continue"] call system1_tests_fnc_decide;

    private _count = count (_group call system1_tests_fnc_maneuvers);
    private _kind = _group getVariable [QGVAR(maneuver), ""];
    private _current = waypointType [_group, currentWaypoint _group];
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_count, 0] call hemtt_fnc_assertEq;
    [_kind, ""] call hemtt_fnc_assertEq;
    [_current, "SAD"] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["completed maneuver is deleted", {
    private _id = 900104;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    [_id, "flank"] call system1_tests_fnc_decide;
    // Stands in for the group reaching the maneuver point.
    _group setCurrentWaypoint [_group, currentWaypoint _group + 1];

    private _kind = [_group, true] call System1_fnc_clearManeuvers;
    private _count = count (_group call system1_tests_fnc_maneuvers);
    private _current = waypointType [_group, currentWaypoint _group];
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_kind, ""] call hemtt_fnc_assertEq;
    [_count, 0] call hemtt_fnc_assertEq;
    [_current, "SAD"] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["same choice after a completed maneuver starts a new one", {
    private _id = 900105;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    [_id, "flank"] call system1_tests_fnc_decide;
    _group call system1_tests_fnc_mark;
    _group setCurrentWaypoint [_group, currentWaypoint _group + 1];
    [_id, "flank"] call system1_tests_fnc_decide;

    private _descriptions = (_group call system1_tests_fnc_maneuvers) apply { waypointDescription _x };
    private _current = waypointName [_group, currentWaypoint _group];
    private _next = waypointType [_group, currentWaypoint _group + 1];
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_descriptions, [""]] call hemtt_fnc_assertEq;
    [_current, MANEUVER_WP_NAME] call hemtt_fnc_assertEq;
    [_next, "SAD"] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["kind left without its waypoint does not block a maneuver", {
    private _id = 900106;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    _group setVariable [QGVAR(maneuver), "flank"];
    [_id, "flank"] call system1_tests_fnc_decide;

    private _count = count (_group call system1_tests_fnc_maneuvers);
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_count, 1] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

// Cover: the enemy stands to the north, so cover to the north is toward it.

system1_tests_fnc_coverTarget = {
    private _maneuvers = _this call system1_tests_fnc_maneuvers;
    [count _maneuvers, if (_maneuvers isEqualTo []) then { [] } else { waypointPosition (_maneuvers select 0) }]
};

["cover goes to the nearest building away from the enemy", {
    private _id = 900107;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    private _leader = leader _group;
    // The northern house is nearer but toward the enemy.
    private _toward = [_leader getPos [60, 0]] call system1_tests_fnc_building;
    private _away = [_leader getPos [120, 180]] call system1_tests_fnc_building;
    [_id, "cover"] call system1_tests_fnc_decide;

    (_group call system1_tests_fnc_coverTarget) params ["_count", "_target"];
    private _offset = if (_target isEqualTo []) then { -1 } else { _target distance2D _away };
    private _kind = _group getVariable [QGVAR(maneuver), ""];
    private _current = waypointName [_group, currentWaypoint _group];
    private _timeout = waypointTimeout [_group, currentWaypoint _group];
    { deleteVehicle _x } forEach [_toward, _away];
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_count, 1] call hemtt_fnc_assertEq;
    [_offset >= 0 && _offset < 1, str _offset] call hemtt_fnc_assert;
    [_kind, "cover"] call hemtt_fnc_assertEq;
    [_current, MANEUVER_WP_NAME] call hemtt_fnc_assertEq;
    [_timeout, COVER_HOLD_TIME] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["cover toward the enemy is taken when it is short of it", {
    private _id = 900108;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    private _house = [(leader _group) getPos [100, 0]] call system1_tests_fnc_building;
    [_id, "cover"] call system1_tests_fnc_decide;

    (_group call system1_tests_fnc_coverTarget) params ["_count", "_target"];
    private _offset = if (_target isEqualTo []) then { -1 } else { _target distance2D _house };
    deleteVehicle _house;
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_count, 1] call hemtt_fnc_assertEq;
    [_offset >= 0 && _offset < 1, str _offset] call hemtt_fnc_assert;
}] call hemtt_fnc_test;

["cover past the enemy is skipped", {
    private _id = 900109;
    ([_id, 100] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    private _house = [(leader _group) getPos [150, 0]] call system1_tests_fnc_building;
    [_id, "cover"] call system1_tests_fnc_decide;

    private _count = count (_group call system1_tests_fnc_maneuvers);
    private _kind = _group getVariable [QGVAR(maneuver), ""];
    private _current = waypointType [_group, currentWaypoint _group];
    deleteVehicle _house;
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_count, 0] call hemtt_fnc_assertEq;
    [_kind, ""] call hemtt_fnc_assertEq;
    [_current, "SAD"] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["cover without any cover is skipped", {
    private _id = 900110;
    ([_id] call system1_tests_fnc_stageDecision) params ["_group", "_enemies"];
    [_id, "cover"] call system1_tests_fnc_decide;

    private _count = count (_group call system1_tests_fnc_maneuvers);
    [_id, [_group, _enemies]] call system1_tests_fnc_unstage;

    [_count, 0] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;
