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
    _group setVariable [QGVAR(initialRounds), _group call System1_fnc_countRounds];

    private _text = _group call System1_fnc_collectContext;
    [_group] call system1_tests_fnc_delete;

    [_text, "TASK none. GRP 2/2 alive, 0 wnd, hp 100%. CAS 0. AMMO 100%. CONTACTS none."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;

["group in contact", {
    private _origin = call system1_tests_fnc_origin;
    private _group = [west, "B_Soldier_F", [_origin, _origin vectorAdd [3, -5, 0], _origin vectorAdd [-3, -5, 0]]] call system1_tests_fnc_spawn;
    (units _group) params ["_leader", "_wounded", "_dead"];
    _wounded setDamage 0.3;
    _dead setDamage 1;
    _group setVariable [QGVAR(initialSize), 4];
    // Twice what the survivors carry: 50%.
    _group setVariable [QGVAR(initialRounds), 2 * (_group call System1_fnc_countRounds)];

    // 410 m rounds to 400 m; 45 degrees is northeast.
    private _wp = _group addWaypoint [_leader getPos [410, 45], 0];
    _wp setWaypointType "SAD";
    _group setCurrentWaypoint _wp;

    // Listed out of distance order, and off the 50 m and compass grid, to exercise sorting and rounding.
    // All within 500 m: reveal has no effect beyond that on the test world.
    private _enemies = [east, "O_Soldier_F", [_leader getPos [460, 300], _leader getPos [160, 10], _leader getPos [260, 90]]] call system1_tests_fnc_spawn;
    { _leader reveal [_x, 4] } forEach units _enemies;
    sleep 1;

    private _maxContacts = GVARMAIN(maxContacts);
    GVARMAIN(maxContacts) = 2;
    private _text = _group call System1_fnc_collectContext;
    GVARMAIN(maxContacts) = _maxContacts;
    [_group, _enemies] call system1_tests_fnc_delete;

    [_text, "TASK SAD 400m northeast. GRP 2/4 alive, 1 wnd, hp 85%. CAS 2. AMMO 50%. CONTACTS inf 150m north, inf 250m east (+1 more)."] call hemtt_fnc_assertEq;
}] call hemtt_fnc_test;
