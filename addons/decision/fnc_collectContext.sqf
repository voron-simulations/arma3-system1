#include "script_component.hpp"

/*
 * Renders the group's situation into the text the decision model is asked about.
 * Format: docs/reference/context-format.md
 * Arguments: 0: group <GROUP>
 * Return: <STRING>
 */
params [["_group", grpNull, [grpNull]]];

// Rounded to 50 m so that tick-to-tick jitter doesn't change the text.
private _fnc_distance = { 0 max (50 * round (_this / 50)) };
private _fnc_compass = { COMPASS_POINTS select ((round ((((_this mod 360) + 360) mod 360) / 45)) mod 8) };

private _leader = leader _group;

private _task = "TASK none.";
private _waypoints = waypoints _group;
private _wpIndex = currentWaypoint _group;
if (_wpIndex < count _waypoints) then {
    private _wp = _waypoints select _wpIndex;
    private _wpPos = waypointPosition _wp;
    private _wpType = waypointType _wp;
    if (_wpType != "") then {
        _task = format ["TASK %1 %2m %3.", toUpper _wpType, (_leader distance2D _wpPos) call _fnc_distance, (_leader getDir _wpPos) call _fnc_compass];
    };
};

// Each unit counts once, under the first status that applies, so the four numbers add up to the group.
private _casualties = 0;
private _injured = 0;
private _noAmmo = 0;
private _ok = 0;
{
    switch (true) do {
        case (!alive _x || { lifeState _x == "INCAPACITATED" }): { _casualties = _casualties + 1 };
        case (damage _x > 0): { _injured = _injured + 1 };
        case (!someAmmo _x): { _noAmmo = _noAmmo + 1 };
        default { _ok = _ok + 1 };
    };
} forEach units _group;

// Contacts the text would describe alike are counted together; distance first so that sort orders buckets nearest first.
private _buckets = createHashMap;
{
    // Tank is a LandVehicle too, so the more specific kinds go first.
    private _category = switch (true) do {
        case (_x isKindOf "Man"): { "inf" };
        case (_x isKindOf "Tank"): { "armor" };
        case (_x isKindOf "Air"): { "air" };
        case (_x isKindOf "StaticWeapon"): { "static" };
        case (_x isKindOf "LandVehicle"): { "veh" };
        default { "other" };
    };
    private _key = [(_leader distance2D _x) call _fnc_distance, _category, (_leader getDir _x) call _fnc_compass];
    _buckets set [_key, (_buckets getOrDefault [_key, 0]) + 1];
} forEach (_leader targets [true]);
private _keys = keys _buckets;
_keys sort true;

private _contactsText = "CONTACTS none.";
if (_keys isNotEqualTo []) then {
    private _listed = _keys apply {
        _x params ["_distance", "_category", "_compass"];
        format ["%1 %2 %3m %4", _buckets get _x, _category, _distance, _compass]
    };
    _contactsText = format ["CONTACTS %1.", _listed joinString ", "];
};

[
    _task,
    format ["GRP %1 OK, %2 NO AMMO, %3 INJURED, %4 CAS.", _ok, _noAmmo, _injured, _casualties],
    _contactsText
] joinString " "
