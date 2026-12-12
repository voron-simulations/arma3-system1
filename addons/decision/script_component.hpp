#define COMPONENT decision
#define COMPONENT_BEAUTIFIED Decision

#include "\dw\system1\addons\main\script_mod.hpp"

#define MANEUVER_WP_NAME "system1_maneuver"

// The question asked each tick. Option names must match the cases in fnc_applyDecision.
// Each description says when its option applies: with bare descriptions the model ignored running out of ammunition.
// Retreat names the lack of cover so that it and cover don't both describe a strong enemy close by.
#define DECISION_INSTRUCTIONS "Choose the infantry group's next action given its state."
#define DECISION_OPTIONS [ \
    ["continue", "keep the current task: the group can fight and the enemies are far away or clearly weaker"], \
    ["retreat", "withdraw from the contacts: the group has lost most of its fighting men, is out of ammunition, or faces much stronger enemies close by and has no cover near"], \
    ["flank", "maneuver around the contacts: the group can fight, but a comparable enemy force or a static weapon close ahead blocks its task"], \
    ["cover", "take cover in a nearby building or forest: the group can still fight, but faces enemies it cannot fight in the open and cover is close by"] \
]

#define COMPASS_POINTS ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]

// Tuned for infantry on foot: far enough to break contact, close enough that the order completes within a tick or two.
#define RETREAT_DISTANCE 300
#define FLANK_SIDE_DISTANCE 150
#define FLANK_FORWARD_DISTANCE 50

// Cover a group on foot reaches within a decision interval; the search runs every tick for every group, so it stays small.
#define COVER_RADIUS 200
// House covers terrain and mission-placed buildings alike; those without building positions can't be entered.
#define COVER_BUILDING_CLASSES ["House"]
// selectBestPlaces samples a grid of (2 * radius / precision)^2 points: 256 here.
#define COVER_FOREST_PRECISION 25
#define COVER_FOREST_SAMPLES 8
// The forest value of a sample is 0 to 1; below half it is a few trees, not a wood to hide in.
#define COVER_FOREST_MIN 0.5
// Cover within this angle of the enemies' bearing leads toward what the group cannot fight in the open.
#define COVER_ENEMY_ANGLE 45
// Seconds the group stays in cover before resuming its task, unless the next decision keeps it there.
#define COVER_HOLD_TIME [40, 60, 80]
