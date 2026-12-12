// Staging helpers shared by the test files, which may run in any order.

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

// An enterable house: the test world has no buildings of its own, and fnc_findCover only counts buildings with
// positions inside.
system1_tests_fnc_building = {
    params ["_pos"];
    createVehicle ["Land_i_House_Small_01_V1_F", _pos, [], 0, "CAN_COLLIDE"]
};

// `_count` positions on a short east-west line through `_center`, so a group or enemy force stands together and
// every distance and bearing from the leader rounds as if it were one point.
system1_tests_fnc_line = {
    params ["_center", "_count"];
    private _positions = [];
    for "_i" from 0 to (_count - 1) do {
        _positions pushBack (_center vectorAdd [3 * _i - 1.5 * (_count - 1), 0, 0]);
    };
    _positions
};
