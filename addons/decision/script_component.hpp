#define COMPONENT decision
#define COMPONENT_BEAUTIFIED Decision

#include "\dw\system1\addons\main\script_mod.hpp"

#define MANEUVER_WP_NAME "system1_maneuver"

// The question asked each tick. Option names must match the cases in fnc_applyDecision.
// Each description says when its option applies: with bare descriptions the model ignored running out of ammunition.
#define DECISION_INSTRUCTIONS "Choose the infantry group's next action given its state."
#define DECISION_OPTIONS [ \
    ["continue", "keep the current task: the group can fight and the enemies are far away or clearly weaker"], \
    ["retreat", "withdraw from the contacts: the group has lost most of its fighting men, is out of ammunition, or faces much stronger enemies close by"], \
    ["flank", "maneuver around the contacts: the group can fight, but a comparable enemy force or a static weapon close ahead blocks its task"] \
]

#define COMPASS_POINTS ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]

// Tuned for infantry on foot: far enough to break contact, close enough that the order completes within a tick or two.
#define RETREAT_DISTANCE 300
#define FLANK_SIDE_DISTANCE 150
#define FLANK_FORWARD_DISTANCE 50
