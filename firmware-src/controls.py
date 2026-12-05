# =========================================================
# STANDBY, ZOOM AND SLEEP-NOW
#
# Not for burn-in: this is an IPS LCD, where that is not a failure mode. The
# backlight is what ages, and it is most of what the board draws, so there is
# no reason to run it while the PC it reports on is asleep.
#
# Sampling carries on while dark, so waking shows a real 30 minutes of history
# rather than an empty graph.
#
# Three of the four buttons do something once the panel is actually lit; the
# fourth only ever wakes it. `key0` (zoom) is the bottom-right button on this
# board and rotation, `key1` (sleep-now) is bottom-left - not what
# `tft_buttons.py`'s own comments claim, since those describe a different
# program's screen orientation, not this one's. Confirmed on actual hardware;
# if the board or rotation ever changes, don't trust this either without
# checking again. `key2` steps the bottom header row (see rows.py) and is one
# of the two top buttons - which of them has not been checked on hardware, so
# if it turns out to be the other one, swap the index rather than the wiring.
#
# A button does its job once it has been held for BUTTON_HOLD_MS, and shows it
# while it is: whatever it is about to change starts to come apart - the
# bottom row for the row button, the graphs for zoom, the whole screen for
# sleep - worse the longer the hold goes on, and the moment it acts the new
# state glitches into place. That is the debounce - a stray read cannot hold
# anything for half a second - and it is also the answer to whether a press is
# registering at all, which a silent debounce never gave. Letting go early
# lets it settle back as it was.
#
# While dark, all four are equivalent and there is nothing to tear:
# any of them held for BUTTON_WAKE_MS wakes the panel, and that press is then
# spent - it has to be let go before a button does anything else, so the
# press that woke the panel is not also the first of whatever that button
# does.
# =========================================================
import time

import graphs
import header
import history
import link
import mouse
import rows
import tear
import thermistor
from config import (ZOOM_LEVELS, STANDBY_AFTER_MS, ROTATING_MS, BUTTON_HOLD_MS,
                    BUTTON_WAKE_MS, BUTTON_RELEASE_MS, GLITCH_MS, GLITCH_MAX)
from graphs import draw_temp_graph, draw_power_graph
from header import draw_static_screen, draw_temperature, draw_pc_panel
from rows import ROW_MOUSE
from screen import (tft, temp_buf, pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H,
                    TEMP_BUF_SCREEN_X, TEMP_BUF_SCREEN_Y, TEMP_BUF_W, TEMP_BUF_H)
from tear import TEAR_ROW, TEAR_GRAPHS, TEAR_HEADER

try:
    import st7789.config.tft_buttons as tft_buttons
    wake_keys = tuple(getattr(tft_buttons.Buttons(), "key%d" % i) for i in range(4))
except Exception:
    wake_keys = ()          # no buttons wired; the PC link still wakes it

BTN_ZOOM  = 0
BTN_SLEEP = 1
BTN_ROW   = 2           # anything past this only wakes the panel

# The hold in progress. Cheap tactile switches on a board like this can have
# marginal contact that reads released for a look or two even mid-hold, not
# just bounce right at the transition, so a hold is only over once the button
# has read released for BUTTON_RELEASE_MS on end; shorter gaps just do not
# count towards it. And once a hold has done its job it is spent until it is
# let go that thoroughly, however long the finger stays - which is what keeps
# sleep-now from waking the panel straight back up.
_btn_held = -1          # which button, or -1
_btn_held_ms = 0        # how long it has been held
_btn_up_ms = 0          # how long it has read released since
_btn_spent = False      # it has done its job and is waiting to be let go
_btn_last_ms = None     # ticks at the last look, to measure the next against

standby = False

# What each button tears: zoom the graphs, sleep everything, the row its row.
_BUTTON_TEARS = (TEAR_GRAPHS, TEAR_ROW | TEAR_GRAPHS | TEAR_HEADER, TEAR_ROW)

# Set when standby was entered by the sleep-now button rather than the idle
# timeout - see poll_standby's use of it below.
_manual_sleep = False

_anim_last_ms = None    # ticks at the last animate, to measure the next by

def _standby_due():
    """
    Whether to go dark.

    Never on a Pico that has not once heard from a PC: that is standalone use,
    where the coolant half works perfectly well on its own and blanking it
    would just look broken.
    """
    return (STANDBY_AFTER_MS > 0
            and link.pc_last_ms is not None
            and link.idle_ms > STANDBY_AFTER_MS)


def enter_standby(manual=False):
    global standby, _manual_sleep
    tear.what = tear.level = tear.settle_ms = rows.banner_ms = 0
    standby = True
    _manual_sleep = manual
    # Backlight first: the panel may show anything on its way into sleep, and
    # there is no reason for that to be visible.
    if tft.backlight is not None:
        tft.backlight.value(0)
    tft.sleep_mode(True)


def leave_standby():
    global standby, _manual_sleep
    standby = False
    _manual_sleep = False
    link.idle_ms = 0
    tft.sleep_mode(False)
    time.sleep_ms(120)                # the ST7789 wants this after SLPOUT
    # Nothing was drawn while dark and the panel's contents are not worth
    # trusting, so rebuild the screen before lighting it.
    draw_static_screen()
    header.last_temp_key = None       # force the cached panels to redraw
    header.last_pc_key = None
    if tft.backlight is not None:
        tft.backlight.value(1)


def _cycle_zoom():
    """
    Step to the next window in ZOOM_LEVELS, wrapping back to the full one. The
    glitch that follows is what draws it - at once, not up to GRAPH_PERIOD_MS
    later, which is the point of a button for this.
    """
    graphs.zoom_level = (graphs.zoom_level + 1) % len(ZOOM_LEVELS)


def _redraw(what):
    """Draw the parts in `what` again, as torn as they now are."""
    if standby or not what:
        return
    if what & (TEAR_ROW | TEAR_HEADER) and draw_pc_panel():
        tft.blit_buffer(pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H)
    if what & TEAR_HEADER and draw_temperature(thermistor.coolant_c):
        tft.blit_buffer(temp_buf, TEMP_BUF_SCREEN_X, TEMP_BUF_SCREEN_Y,
                        TEMP_BUF_W, TEMP_BUF_H)
    if what & TEAR_GRAPHS:
        history.push_live()
        try:
            draw_temp_graph()
            draw_power_graph()
        finally:
            history.pop_live()


def _set_tear(what, level):
    if tear.what and what != tear.what and tear.level:
        old = tear.what
        tear.level = 0
        _redraw(old)                    # put the other part back as it was
    if what == tear.what and level == tear.level:
        return
    tear.what, tear.level = what, level
    _redraw(what)


def _settle(what, level=GLITCH_MAX):
    """Let `what` heal from `level`, over that share of GLITCH_MS."""
    tear.settle_ms = GLITCH_MS * level // GLITCH_MAX
    tear.level = -1                     # draw it again, whatever was there
    _set_tear(what, level)


def poll_standby():
    """
    Going dark when the PC has been gone long enough, and lighting back up
    when it returns.

    A panel put to sleep by its button is not woken by the PC: the PC was
    already talking when the panel went dark on purpose, so it "still talking"
    a moment later says nothing. That check is for the idle-timeout case,
    where the PC being fresh again means it was gone - silent for the whole
    `STANDBY_AFTER_MS` - and has only just come back.
    """
    if standby:
        if not _manual_sleep and link.pc_link_fresh():
            leave_standby()
    elif _standby_due():
        enter_standby()


def _button_action(index):
    """
    Do a button's job, and glitch its result into place. Going back to
    rotating need not change what the row shows, so the row says ROTATING for
    a moment first.
    """
    if index == BTN_ZOOM:
        _cycle_zoom()
        _settle(TEAR_GRAPHS)
    elif index == BTN_SLEEP:
        enter_standby(manual=True)
    else:
        rows.cycle_mode()
        if rows.auto:
            rows.banner_ms = ROTATING_MS
        _settle(TEAR_ROW)


def poll_buttons():
    """
    One look at the buttons. Called every BUTTON_POLL_MS while the main loop
    waits out its tick, so a hold is timed far finer than the tick is.

    See the top of this file for the rules; this is them, in order: no
    button down, a button newly down, a button still down.
    """
    global _btn_held, _btn_held_ms, _btn_up_ms, _btn_spent, _btn_last_ms

    now = time.ticks_ms()
    elapsed = 0 if _btn_last_ms is None else time.ticks_diff(now, _btn_last_ms)
    _btn_last_ms = now

    down = -1
    index = 0
    for key in wake_keys:
        if key.value() == 0:
            down = index
            break
        index += 1

    if down < 0:
        if _btn_held < 0:
            return
        _btn_up_ms += elapsed
        if _btn_up_ms < BUTTON_RELEASE_MS:
            return                    # a flicker, or not let go for long yet
        if not _btn_spent and tear.level > 0:
            _settle(tear.what, tear.level)      # given up on: let it heal
        _btn_held = -1
        _btn_spent = False
        return

    if down != _btn_held:
        if not _btn_spent and tear.level > 0:
            _settle(tear.what, tear.level)      # swapped for another mid-hold
        _btn_held = down
        _btn_held_ms = 0
        _btn_up_ms = 0
        _btn_spent = False
        return

    _btn_up_ms = 0
    if _btn_spent:
        return
    _btn_held_ms += elapsed

    if standby:
        if _btn_held_ms >= BUTTON_WAKE_MS:
            _btn_spent = True
            leave_standby()
        return
    if down > BTN_ROW:
        return

    if _btn_held_ms >= BUTTON_HOLD_MS:
        _btn_spent = True
        _button_action(down)
    else:
        tear.settle_ms = 0
        _set_tear(_BUTTON_TEARS[down],
                  1 + _btn_held_ms * GLITCH_MAX // BUTTON_HOLD_MS)


def animate():
    """
    Everything that moves faster than a tick: a tear healing, ROTATING giving
    the row back, and the mouse row's turns. Called between the buttons'
    looks.
    """
    global _anim_last_ms
    now = time.ticks_ms()
    elapsed = 0 if _anim_last_ms is None else time.ticks_diff(now, _anim_last_ms)
    _anim_last_ms = now
    if rows.banner_ms > 0:
        rows.banner_ms -= elapsed
        if rows.banner_ms <= 0:
            _settle(TEAR_ROW)           # and into whatever the rotation shows
    if tear.settle_ms > 0:
        tear.settle_ms -= elapsed
        _set_tear(tear.what, 0 if tear.settle_ms <= 0
                  else 1 + (tear.settle_ms - 1) * GLITCH_MAX // GLITCH_MS)
    if rows.mode != ROW_MOUSE or mouse.left_min(link.pc_link_fresh()) is None:
        mouse.face_ms = 0
        return
    mouse.face_ms += elapsed
    if not standby and draw_pc_panel():
        tft.blit_buffer(pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H)
