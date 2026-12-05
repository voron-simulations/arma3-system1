#include "..\script_component.hpp"

// A land position with room around it, so spawned infantry neither swims nor drowns whatever the test world.
system1_tests_fnc_origin = {
    private _step = 1000;
    private _clear = {
        params ["_pos"];
        [[0, 0], [700, 0], [-700, 0], [0, 700], [0, -700]] findIf { surfaceIsWater (_pos vectorAdd (_x + [0])) } < 0
    };
    private _origin = [worldSize / 2, worldSize / 2, 0];
    if !([_origin] call _clear) then {
        for "_i" from _step to (worldSize - _step) step _step do {
            for "_j" from _step to (worldSize - _step) step _step do {
                if ([[_i, _j, 0]] call _clear) exitWith { _origin = [_i, _j, 0] };
            };
            if ([_origin] call _clear) exitWith {};
        };
    };
    _origin
};

// Units that stay where they are put and never fire, so positions and damage stay as the test sets them.
system1_tests_fnc_spawn = {
    params ["_side", "_type", "_positions"];
    private _group = createGroup [_side, true];
    {
        private _unit = _group createUnit [_type, _x, [], 0, "CAN_COLLIDE"];
        _unit disableAI "PATH";
    } forEach _positions;
    _group setCombatMode "BLUE";
    _group
};

system1_tests_fnc_delete = {
    {
        { deleteVehicle _x } forEach units _x;
        deleteGroup _x;
    } forEach _this;
};

["quiet group", {
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin, _origin vectorAdd [0, -5, 0]]] call system1_tests_fnc_spawn;
    private _text = _group call System1_fnc_collectContext;
    [_group] call system1_tests_fnc_delete;

    [_text, "Task: none. Group of 2 men: 2 fit, 0 out of ammunition, 0 injured, 0 dead or incapacitated. Known enemies: none."] call hemtt_fnc_assertEq;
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

    [_text, "Task: search and destroy at a point 400 m to the northeast. Group of 5 men: 1 fit, 1 out of ammunition, 1 injured, 2 dead or incapacitated. Known enemies: 2 soldiers 150 m to the north; 1 soldier 250 m to the east; 1 soldier 450 m to the northwest."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;
