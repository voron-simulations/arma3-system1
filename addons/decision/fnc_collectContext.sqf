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

private _task = "Task: none.";
private _waypoints = waypoints _group;
// The group's own task, not the maneuver ahead of it: judged on the maneuver, the model answered continue and so
// cancelled it, then chose it again on the next tick.
private _wpIndex = -1;
for "_i" from currentWaypoint _group to (count _waypoints - 1) do {
    if (waypointName (_waypoints select _i) != MANEUVER_WP_NAME) exitWith { _wpIndex = _i };
};
if (_wpIndex >= 0) then {
    private _wp = _waypoints select _wpIndex;
    private _wpPos = waypointPosition _wp;
    private _wpType = waypointType _wp;
    if (_wpType != "") then {
        private _action = switch (_wpType) do {
            case "MOVE": { "move to" };
            case "SAD": { "search and destroy at" };
            default { toLower _wpType + " at" };
        };
        _task = format ["Task: %1 a point %2 m to the %3.", _action, (_leader distance2D _wpPos) call _fnc_distance, (_leader getDir _wpPos) call _fnc_compass];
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
private _size = count units _group;
// Zero counts stay in: the model chose worse when "all fit" replaced them.
private _groupText = format ["Group of %1 %2: %3 fit, %4 out of ammunition, %5 injured, %6 dead or incapacitated.",
    _size, ["men", "man"] select (_size == 1), _ok, _noAmmo, _injured, _casualties];

// Contacts the text would describe alike are counted together; distance first so that sort orders buckets nearest first.
private _buckets = createHashMap;
{
    // Tank is a LandVehicle too, so the more specific kinds go first.
    private _nouns = switch (true) do {
        case (_x isKindOf "Man"): { ["soldier", "soldiers"] };
        case (_x isKindOf "Tank"): { ["tank", "tanks"] };
        case (_x isKindOf "Air"): { ["aircraft", "aircraft"] };
        case (_x isKindOf "StaticWeapon"): { ["static weapon", "static weapons"] };
        case (_x isKindOf "LandVehicle"): { ["vehicle", "vehicles"] };
        default { ["other contact", "other contacts"] };
    };
    private _key = [(_leader distance2D _x) call _fnc_distance] + _nouns + [(_leader getDir _x) call _fnc_compass];
    _buckets set [_key, (_buckets getOrDefault [_key, 0]) + 1];
} forEach (_leader targets [true]);
private _keys = keys _buckets;
_keys sort true;

private _contactsText = "Known enemies: none.";
if (_keys isNotEqualTo []) then {
    private _listed = _keys apply {
        _x params ["_distance", "_singular", "_plural", "_compass"];
        private _count = _buckets get _x;
        format ["%1 %2 %3 m to the %4", _count, [_plural, _singular] select (_count == 1), _distance, _compass]
    };
    _contactsText = format ["Known enemies: %1.", _listed joinString "; "];
};

// The model can only weigh cover the state says is there; "none nearby" keeps it from assuming some.
private _coverText = "Cover: none nearby.";
private _cover = _group call FUNCMAIN(findCover);
if (_cover isNotEqualTo []) then {
    private _listed = _cover apply {
        _x params ["_kind", "_pos"];
        format ["%1 %2 m to the %3", _kind, (_leader distance2D _pos) call _fnc_distance, (_leader getDir _pos) call _fnc_compass]
    };
    _coverText = format ["Cover: %1.", _listed joinString "; "];
};

[_task, _groupText, _contactsText, _coverText] joinString " "
