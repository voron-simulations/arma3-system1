#include "script_component.hpp"

/*
 * Deletes the group's maneuver waypoints, keeping it on the waypoint that followed them.
 * Arguments: 0: group <GROUP>, 1: delete only completed ones, keeping one in progress <BOOL>
 * Return: kind of the maneuver still in progress, "" if none <STRING>
 */
params [["_group", grpNull, [grpNull]], ["_completedOnly", false, [false]]];

private _inProgress = false;
// Reversed: deleting re-indexes the waypoints after the deleted one.
for "_i" from (count waypoints _group - 1) to 0 step -1 do {
    if (waypointName [_group, _i] != MANEUVER_WP_NAME) then { continue };
    private _current = currentWaypoint _group;
    if (_completedOnly && { _i >= _current }) then {
        _inProgress = true;
        continue;
    };
    deleteWaypoint [_group, _i];
    // How Arma moves the current index on a delete is undocumented; without this a group could skip its own task.
    private _expected = if (_i < _current) then { _current - 1 } else { _current };
    if (currentWaypoint _group != _expected && { _expected < count waypoints _group }) then {
        _group setCurrentWaypoint [_group, _expected];
    };
};

// The kind is only trusted while its waypoint is there, so a variable left behind cannot keep a maneuver alive.
if (!_inProgress) then { _group setVariable [QGVAR(maneuver), nil] };
_group getVariable [QGVAR(maneuver), ""]
