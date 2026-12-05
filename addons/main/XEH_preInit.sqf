#include "script_component.hpp"

// Server-side settings (isGlobal = 1): the decision loop only runs where the group is local.
[
    QGVARMAIN(endpoint), "EDITBOX",
    ["Endpoint", "URL decision requests are posted to, path included"],
    "System1", "http://localhost:8000/api/alpha/decisions", 1
] call CBA_fnc_addSetting;

[
    QGVARMAIN(model), "EDITBOX",
    ["Model", "Model name sent to the decision model service"],
    "System1", "convaiinnovations/laya-multilingual", 1
] call CBA_fnc_addSetting;

[
    QGVARMAIN(interval), "SLIDER",
    ["Decision interval (s)", "Seconds between decision requests per group"],
    "System1", [5, 300, 30, 0], 1
] call CBA_fnc_addSetting;

INFO("PreInit finished");
