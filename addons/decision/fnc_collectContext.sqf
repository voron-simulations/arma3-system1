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
private _fnc_percent = { 0 max (100 min (round (_this * 100))) };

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

private _alive = units _group select { alive _x };
private _aliveCount = count _alive;
private _initialSize = _group getVariable [QGVAR(initialSize), _aliveCount];
private _damage = 0;
{ _damage = _damage + damage _x } forEach _alive;
private _wounded = { damage _x > 0 } count _alive;
// Average over alive units: survivors at 20% health are in worse shape than casualty counts alone suggest.
private _hp = if (_aliveCount > 0) then { (1 - _damage / _aliveCount) call _fnc_percent } else { 0 };
private _incapacitated = { lifeState _x == "INCAPACITATED" } count _alive;
private _casualties = (0 max (_initialSize - _aliveCount)) + _incapacitated;

private _baseline = _group getVariable [QGVAR(initialRounds), 0];
private _ammo = if (_baseline > 0) then { (_group call FUNCMAIN(countRounds)) / _baseline } else { 0 };

// Distance first so that sort orders contacts nearest first.
private _contacts = (_leader targets [true]) apply {
    // Tank is a LandVehicle too, so the more specific kinds go first.
    private _category = switch (true) do {
        case (_x isKindOf "Man"): { "inf" };
        case (_x isKindOf "Tank"): { "armor" };
        case (_x isKindOf "Air"): { "air" };
        case (_x isKindOf "StaticWeapon"): { "static" };
        case (_x isKindOf "LandVehicle"): { "veh" };
        default { "other" };
    };
    [_leader distance2D _x, _category, _leader getDir _x]
};
_contacts sort true;

private _contactsText = "CONTACTS none.";
if (_contacts isNotEqualTo []) then {
    private _maxContacts = GVARMAIN(maxContacts);
    private _listed = (_contacts select [0, _maxContacts]) apply {
        _x params ["_distance", "_category", "_bearing"];
        format ["%1 %2m %3", _category, _distance call _fnc_distance, _bearing call _fnc_compass]
    };
    private _hidden = (count _contacts) - (count _listed);
    private _more = ["", format [" (+%1 more)", _hidden]] select (_hidden > 0);
    _contactsText = format ["CONTACTS %1%2.", _listed joinString ", ", _more];
};

[
    _task,
    format ["GRP %1/%2 alive, %3 wnd, hp %4%5.", _aliveCount, _initialSize, _wounded, _hp, "%"],
    format ["CAS %1.", _casualties],
    format ["AMMO %1%2.", _ammo call _fnc_percent, "%"],
    _contactsText
] joinString " "
