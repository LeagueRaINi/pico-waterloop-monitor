# =========================================================
# MOUSE
#
# The mouse's battery, and how long it has left.
#
# The bridge sends the level as a whole percentage, so the rate is measured
# between the moments it ticks down rather than off every reading: from the
# first drop after a charge to the latest, over the time the mouse was awake
# and answering. A mouse asleep, or a PC switched off, is not drain, and
# counting it would make a battery look better than it is. A charge starts the
# measurement again but keeps the last rate, which is the best guess there is
# until the new one has fallen far enough to stand on its own.
#
# Kept in memory and nowhere else: a Pico that restarts learns it again after
# DRAIN_MIN_DROP percent, which is a while but not a long while.
# =========================================================
import link
import rows
from config import (DRAIN_MIN_DROP, MOUSE_LEFT_SHOW_MIN, MOUSE_FACE_MS,
                    GLITCH_MS, GLITCH_STEPS)

_awake_ms = 0           # time the mouse has been answering, uncharged
_drain_last = None      # the level last seen, percent
_drain_from = None      # (level, _awake_ms) at the first drop since a charge
drain_rate = None       # percent per awake hour


def track_drain(elapsed_ms):
    """One tick of watching the battery go down. Called by the main loop."""
    global _awake_ms, _drain_last, _drain_from, drain_rate
    if link.pc_mouse_batt is None or not link.pc_link_fresh():
        return
    level = int(link.pc_mouse_batt)
    if link.pc_mouse_chg:
        _drain_last, _drain_from = level, None
        return
    _awake_ms += elapsed_ms
    last = _drain_last
    if last is None or level > last + 1:
        # First sight of it, or charged somewhere this did not see.
        _drain_last, _drain_from = level, None
    elif level == last - 1:
        _drain_last = level
        if _drain_from is None:
            _drain_from = (level, _awake_ms)
        else:
            fallen = _drain_from[0] - level
            hours = (_awake_ms - _drain_from[1]) / 3_600_000
            if fallen >= DRAIN_MIN_DROP and hours > 0:
                drain_rate = fallen / hours
    elif level < last - 1:
        # More than a tick at once: used where this could not count the time.
        # Measure again from here.
        _drain_last, _drain_from = level, (level, _awake_ms)
    # One up is the reading wobbling between two levels, not a charge.


def left_min(live):
    """Minutes of use the battery has left, when that is worth showing."""
    if (not live or drain_rate is None or link.pc_mouse_batt is None
            or link.pc_mouse_chg):
        return None
    left = int(link.pc_mouse_batt * 60 / drain_rate)
    return left if left < MOUSE_LEFT_SHOW_MIN else None


# The mouse row's two faces take turns while there is a time left to show:
# the settings and level, then the time left, half of the row's rotation time
# each (MOUSE_FACE_MS each without one), the glitch between them included.
# Moved on by controls.animate.
face_ms = 0             # how long the row has been taking turns


def _glitch_frame(old, new, t):
    step = t * GLITCH_STEPS // GLITCH_MS
    half = GLITCH_STEPS // 2
    if step < half:
        return old, step + 1                # coming apart
    return new, GLITCH_STEPS - step         # and back together as the other


def face():
    """(face, glitch): face 0 is the settings and level, 1 the time left."""
    each = rows.ROTATE_MS // 2 if rows.ROTATE_MS > 0 else MOUSE_FACE_MS
    steady = each - GLITCH_MS
    t = face_ms % (2 * each)
    if t < steady:
        return 0, 0
    t -= steady
    if t < GLITCH_MS:
        return _glitch_frame(0, 1, t)
    t -= GLITCH_MS
    if t < steady:
        return 1, 0
    return _glitch_frame(1, 0, t - steady)
