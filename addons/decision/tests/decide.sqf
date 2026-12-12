#include "..\script_component.hpp"

// End to end: SQF question -> extension -> decision service -> ExtensionCallback.
// Needs the decision service at system1_endpoint (Laya on localhost:8000 by default).

["invalid request is refused", {
    private _result = "system1" callExtension ["decide", [GVARMAIN(endpoint), GVARMAIN(model), 0, "Task: none.", DECISION_INSTRUCTIONS, [["continue", "keep the current task"]]]];
    _result params ["_output", "_code"];
    [_code, 9, _output] call hemtt_fnc_assertEq;
    [(_output find "at least 2") >= 0, _output] call hemtt_fnc_assert;
}] call hemtt_fnc_test;

["question gets a decision over its options", {
    system1_tests_callbacks = [];
    private _handler = addMissionEventHandler ["ExtensionCallback", {
        params ["_name", "_function", "_data"];
        if (_name == "system1") then { system1_tests_callbacks pushBack [_function, parseSimpleArray _data] };
    }];
    // Far from the ids the decision loop hands out, so applyDecision drops the answer.
    private _id = 900001;
    private _state = "Task: search and destroy at a point 400 m to the northeast. Group of 8 men: 1 fit, 1 out of ammunition, 1 injured, 5 dead or incapacitated. Known enemies: 2 soldiers 150 m to the north. Cover: none nearby.";

    private _result = ["decide", [GVARMAIN(endpoint), GVARMAIN(model), _id, _state, DECISION_INSTRUCTIONS, DECISION_OPTIONS]] call System1_fnc_call;
    [_result, "OK"] call hemtt_fnc_assertEq;

    private _index = -1;
    waitUntil {
        _index = system1_tests_callbacks findIf { (_x select 1 select 0) == _id };
        _index >= 0
    };
    removeMissionEventHandler ["ExtensionCallback", _handler];

    (system1_tests_callbacks select _index) params ["_function", "_data"];
    [_function, "decision", str _data] call hemtt_fnc_assertEq;
    _data params ["", "_choice", "_probabilities", "_confidence"];
    private _names = DECISION_OPTIONS apply { _x select 0 };
    [_probabilities apply { _x select 0 }, _names] call hemtt_fnc_assertEq;
    [_choice in _names, _choice] call hemtt_fnc_assert;
    [_confidence >= 0 && _confidence <= 1, str _confidence] call hemtt_fnc_assert;
}, 30] call hemtt_fnc_test;
