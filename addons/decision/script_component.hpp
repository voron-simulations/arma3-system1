#define COMPONENT decision
#define COMPONENT_BEAUTIFIED Decision

#include "\dw\system1\addons\main\script_mod.hpp"

#define MANEUVER_WP_NAME "system1_maneuver"

// The question asked each tick. Option names must match the cases in fnc_applyDecision.
#define DECISION_INSTRUCTIONS "Choose the infantry group's next action given its state."
#define DECISION_OPTIONS [["continue", "keep the current task"], ["retreat", "withdraw from the contacts"], ["flank", "maneuver around the contacts"]]

#define COMPASS_POINTS ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]

// Tuned for infantry on foot: far enough to break contact, close enough that the order completes within a tick or two.
#define RETREAT_DISTANCE 300
#define FLANK_SIDE_DISTANCE 150
#define FLANK_FORWARD_DISTANCE 50
