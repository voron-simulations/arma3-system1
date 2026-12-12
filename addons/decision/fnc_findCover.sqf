#include "script_component.hpp"

/*
 * Finds the nearest building and the nearest forest within COVER_RADIUS of the group's leader.
 * fnc_collectContext describes them and fnc_applyDecision moves to one, so both see the same cover.
 * Arguments: 0: group <GROUP>
 * Return: [kind, position] pairs, kind "building" or "forest", building first, only the kinds found <ARRAY>
 */
params [["_group", grpNull, [grpNull]]];

private _leader = leader _group;
private _origin = getPosATL _leader;
private _found = [];

// nearestObjects, not nearestTerrainObjects: buildings placed by a mission are cover too. Sorted nearest first.
// A destroyed building, or a house-class object without building positions (a wall, a power line), can't be entered.
private _buildings = nearestObjects [_origin, COVER_BUILDING_CLASSES, COVER_RADIUS, true];
private _index = _buildings findIf { alive _x && { (_x buildingPos -1) isNotEqualTo [] } };
if (_index >= 0) then {
    _found pushBack ["building", getPosATL (_buildings select _index)];
};

// selectBestPlaces returns the densest samples, not the nearest: of those dense enough, take the nearest.
private _forest = (selectBestPlaces [_origin, COVER_RADIUS, "forest", COVER_FOREST_PRECISION, COVER_FOREST_SAMPLES])
    select { (_x select 1) >= COVER_FOREST_MIN && { (_leader distance2D (_x select 0)) <= COVER_RADIUS } }
    apply { [_leader distance2D (_x select 0), _x select 0] };
if (_forest isNotEqualTo []) then {
    _forest sort true;
    private _pos = _forest select 0 select 1;
    _found pushBack ["forest", [_pos select 0, _pos select 1, 0]];
};

_found
