# =========================================================
# TEAR
#
# What a held button is about to change, torn as badly as the hold has got,
# and then healing over GLITCH_MS once it has acted or been let go. The
# drawing code asks torn() whether its part of the screen is torn; controls.py
# is what moves these.
# =========================================================
TEAR_ROW    = 1     # the bottom header row
TEAR_GRAPHS = 2     # both graphs
TEAR_HEADER = 4     # the coolant number and the CPU / GPU rows

what = 0
level = 0
settle_ms = 0           # time left of the tear healing


def torn(part):
    """How badly `part`, one of the TEAR_ bits, is torn right now: 0 for not."""
    return level if what & part else 0
