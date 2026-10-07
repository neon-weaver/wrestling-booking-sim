"""
finishers.py
─────────────
A hand-compiled list of real professional wrestling finishing-move
*technique names* -- used by the "Random" finisher button on the Roster
and Card tabs. Deliberately excludes moves that, in wrestling vocabulary,
function as one specific real performer's identity rather than a move
category (RKO, Stone Cold Stunner, Pedigree, People's Elbow, Styles Clash,
etc.) -- for a fictional promotion, those pull every character toward
imitating that one person. Submission holds are kept even though they
have iconic users, since they read as a hold *category* (like "armbar" in
MMA) rather than a single persona -- many different performers have used
a Figure-Four or a Sharpshooter as their own finisher.
"""

import random

COMMON_FINISHERS = [
    "Powerbomb",
    "Chokeslam",
    "Spear",
    "Piledriver",
    "DDT",
    "Superkick",
    "Moonsault",
    "450 Splash",
    "Frog Splash",
    "German Suplex",
    "Superplex",
    "Brainbuster",
    "Figure-Four Leglock",
    "Sharpshooter",
    "Ankle Lock",
    "Crossface",
    "Boston Crab",
    "Camel Clutch",
    "Cobra Clutch",
    "STF",
    "Powerslam",
    "Sidewalk Slam",
    "Fireman's Carry Slam",
    "Belly-to-Belly Suplex",
    "Dragon Suplex",
    "Death Valley Driver",
    "Torture Rack",
    "Gutwrench Powerbomb",
    "Big Boot",
    "Lariat",
]


def random_finisher() -> str:
    return random.choice(COMMON_FINISHERS)


# Hold-type finishers -- the subset of COMMON_FINISHERS above that's a
# submission hold, not a strike/slam/throw. Used by resolution.py to bump
# a submission finish's weight when the winner's own finisher is a hold.
HOLD_FINISHERS = {
    "Figure-Four Leglock",
    "Sharpshooter",
    "Ankle Lock",
    "Crossface",
    "Boston Crab",
    "Camel Clutch",
    "Cobra Clutch",
    "STF",
    "Torture Rack",
}
