#include "script_component.hpp"

/*
 * Applies a decision from the model by inserting, keeping or deleting a temporary maneuver waypoint: away from the
 * enemies (retreat), round their side (flank) or to cover found by fnc_findCover (cover).
 * Arguments: 0: group id <NUMBER>, 1: choice, one of DECISION_OPTIONS <STRING>,
 *   2: [option, probability] pairs in DECISION_OPTIONS order <ARRAY>, 3: confidence <NUMBER>
 */
params ["_id", "_choice", "_probabilities", "_confidence"];

private _group = GVAR(groups) getOrDefault [_id, grpNull];
if (isNull _group) exitWith {
    // The group died while the request was in flight.
    INFO_1("decision for unknown group id %1 dropped",_id);
};
_group setVariable [QGVAR(inFlight), false];

INFO_4("group %1 decision %2, probabilities %3, confidence %4",_group,_choice,_probabilities,_confidence);

// Recomputing a maneuver from where the group now stands every tick would keep it from ever completing.
if (_choice == ([_group, true] call FUNCMAIN(clearManeuvers))) exitWith {
    INFO_2("group %1: %2 in progress, kept",_group,_choice);
};
// Continue resumes the group's own task; another maneuver replaces this one.
[_group, false] call FUNCMAIN(clearManeuvers);

if (_choice == "continue") exitWith {};

private _leader = leader _group;
private _enemies = _leader targets [true];
if (_enemies isEqualTo []) exitWith {
    INFO_1("group %1: no known enemies left, maneuver skipped",_group);
};

private _sum = [0, 0];
{
    private _p = getPosASL _x;
    _sum = [(_sum select 0) + (_p select 0), (_sum select 1) + (_p select 1)];
} forEach _enemies;
private _centroid = [(_sum select 0) / count _enemies, (_sum select 1) / count _enemies];
private _enemyBearing = _leader getDir _centroid;

private _target = [];
private _behaviour = "";
private _combatMode = "";
private _speed = "";
// Only cover holds the group at its waypoint; maneuvers complete on arrival.
private _timeout = [0, 0, 0];
switch (_choice) do {
    case "retreat": {
        _target = _leader getPos [RETREAT_DISTANCE, _enemyBearing + 180];
        _behaviour = "AWARE";
        _speed = "FULL";
    };
    case "flank": {
        // Go round the side where fewer enemies are known.
        private _onRight = { ((_leader getDir _x) - _enemyBearing + 360) % 360 < 180 } count _enemies;
        private _sideBearing = _enemyBearing + ([-90, 90] select (_onRight <= count _enemies - _onRight));
        _target = (_leader getPos [FLANK_SIDE_DISTANCE, _sideBearing]) getPos [FLANK_FORWARD_DISTANCE, _enemyBearing];
        _behaviour = "COMBAT";
        _speed = "NORMAL";
    };
    case "cover": {
        private _fnc_offEnemy = { abs ((((_leader getDir _this) - _enemyBearing) + 540) % 360 - 180) > COVER_ENEMY_ANGLE };
        private _nearestEnemy = selectMin (_enemies apply { _leader distance2D _x });
        private _covers = ((_group call FUNCMAIN(findCover)) apply { _x select 1 }) apply { [_leader distance2D _x, _x] };
        _covers sort true;
        // Nearest cover away from the enemies; failing that, the nearest one short of every enemy, so the group
        // never has to pass them to reach it.
        private _pick = _covers findIf { (_x select 1) call _fnc_offEnemy };
        if (_pick < 0) then { _pick = _covers findIf { (_x select 0) < _nearestEnemy } };
        if (_pick < 0) exitWith {
            INFO_1("group %1: no cover short of or away from the enemies, cover skipped",_group);
        };
        _target = _covers select _pick select 1;
        _behaviour = "COMBAT";
        _speed = "FULL";
        _timeout = COVER_HOLD_TIME;
    };
    default { ERROR_1("unknown decision '%1'",_choice); };
};

if (_target isEqualTo []) exitWith {};

// Insert before the group's own waypoints so that they resume once the maneuver is done.
private _index = currentWaypoint _group;
private _wp = _group addWaypoint [_target, 0, _index, MANEUVER_WP_NAME];
_wp setWaypointType "MOVE";
_wp setWaypointBehaviour _behaviour;
_wp setWaypointSpeed _speed;
_wp setWaypointTimeout _timeout;
_group setCurrentWaypoint _wp;
_group setVariable [QGVAR(maneuver), _choice];
