# =========================================================
# THE BOTTOM HEADER ROW
#
# What the bottom header row is showing. The pump is the one the loop cares
# about; the next three are the same row spent on the PC's frame metrics
# instead, for when the interesting question is what the machine is doing
# rather than how warm the water is; and the last is the mouse in the hand.
#
# One row rather than a fourth: at 16px a row the header holds three, and
# coolant, CPU and GPU are not negotiable. Taking turns keeps every mode
# full-size and readable across the room, which a squeezed-in fourth row would
# not be.
#
# NAMES is what says how many there are, and these index header.ROW_DRAW,
# which is what actually draws them - so a mode added here needs a name, in
# the same order, a drawer there, and a line in _has_data.
# =========================================================
import link
from config import ROW_ROTATE_MS, ROW_ROTATION, PUMP_MIN_RPM

ROW_PUMP      = 0   # pump RPM
ROW_FPS       = 1   # current frame rate, and what is limiting it
ROW_FRAME     = 2   # frame time in milliseconds
ROW_MOUSE     = 3   # mouse DPI, polling rate and battery level
# What the notice calls each of them, and what config.py and
# monitor_settings.py may.
NAMES = ("PUMP", "FPS", "FRAME", "MOUSE")


def _modes(names):
    """The modes `names` lists, in its order; names not in NAMES are skipped."""
    return tuple(NAMES.index(str(name).upper())
                 for name in names
                 if str(name).upper() in NAMES)


# What the row steps through by itself, and for how long apiece: config.py's
# choice, unless this Pico has its own in a `monitor_settings.py` at the root
# of its filesystem - which a deploy leaves alone, since it did not put it
# there:
#
#     ROW_ROTATION = ("FPS", "MOUSE")
#     ROW_ROTATE_MS = 8000
#
# Names it does not know are skipped, and a file that does not even run is
# ignored, rather than either stopping the display at boot; a list with no
# name it knows leaves the rotation as config.py has it.
ROTATE_MS = ROW_ROTATE_MS
ROTATION = _modes(ROW_ROTATION)
try:
    import monitor_settings
except Exception:
    monitor_settings = None
if monitor_settings is not None:
    ROTATE_MS = getattr(monitor_settings, "ROW_ROTATE_MS", ROTATE_MS)
    _wanted = _modes(getattr(monitor_settings, "ROW_ROTATION", ()))
    if _wanted:
        ROTATION = _wanted

# Rotating by itself, or pinned to one mode by the button.
auto = ROTATE_MS > 0
mode = ROTATION[0] if auto else ROW_PUMP
_slot = 0           # where in ROTATION the rotation has got to
# How long the mode on screen has had. Counted up by the main loop rather than
# measured against ticks_ms, for the reason link.idle_ms is.
_dwell_ms = 0
banner_ms = 0       # time left of ROTATING in the row


def _after_press():
    """
    What the row button makes of the row, as `(rotating, mode)`: from
    rotating, to pinned on each mode in turn, and back to rotating. With
    rotation switched off it only steps and wraps.
    """
    if auto:
        return False, 0
    if mode + 1 < len(NAMES) or ROTATE_MS <= 0:
        return False, (mode + 1) % len(NAMES)
    return True, mode


def cycle_mode():
    """
    The row button's job. Drawn by the glitch that follows, like the zoom.
    """
    global mode, auto
    auto, mode = _after_press()
    if auto:
        _show_next(-1)


def _has_data(mode):
    """Whether `mode` has a number to show, rather than dashes."""
    if mode == ROW_PUMP:
        return link.pc_pump is not None
    if mode == ROW_FPS:
        return link.pc_fps is not None
    if mode == ROW_MOUSE:
        return link.pc_dpi is not None or link.pc_mouse_batt is not None
    return link.pc_frame_ms is not None


def _show_next(after):
    """
    Move the rotation on to the first mode past slot `after` with something
    to show - which is `after` itself again when it is the only one. With
    nothing to show anywhere, which is what no PC looks like, it rests on the
    first, dashes and all.
    """
    global mode, _slot, _dwell_ms
    count = len(ROTATION)
    slot = 0
    if link.pc_link_fresh():
        for step in range(1, count + 1):
            candidate = (after + step) % count
            if _has_data(ROTATION[candidate]):
                slot = candidate
                break
    _slot = slot
    mode = ROTATION[slot]
    _dwell_ms = 0


def rotate(elapsed_ms):
    """
    One tick of the bottom row rotating by itself; nothing while it is pinned.

    A mode gets ROTATE_MS and then the next one with something to show
    does. One that loses its data mid-turn - the game was closed, the mouse
    went to sleep - gives way at once rather than sitting on dashes until its
    time is up. Passing those over is also what leaves a desktop with nothing
    rendering and nobody at the mouse showing the pump, exactly as it did
    before any of this.

    A stalled pump holds the row for as long as it lasts. It is the one
    failure on this display that matters, and an alarm that spends three
    quarters of its time rotated out of sight is not much of one.
    """
    global mode, _dwell_ms
    if not auto:
        return
    live = link.pc_link_fresh()
    if live and link.pc_pump is not None and link.pc_pump < PUMP_MIN_RPM:
        mode = ROW_PUMP
        _dwell_ms = 0
        return
    _dwell_ms += elapsed_ms
    if (_dwell_ms >= ROTATE_MS
            or mode != ROTATION[_slot]     # the pump has recovered
            or not (live and _has_data(mode))):
        _show_next(_slot)
