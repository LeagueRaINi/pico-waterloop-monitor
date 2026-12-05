# =========================================================
# THE DISPLAY PROGRAM
#
# None of firmware-src/ is copied to the Pico as it is. tools/build_firmware.py
# compiles each module here to firmware/<name>.mpy, and firmware/main.py
# imports this one: compiling 75 KB of source on the Pico itself took most of
# the heap for a moment, and the program had grown to where that moment no
# longer fit. Edit here, then run the build script; CI fails if the two
# disagree.
#
# This file is only the main loop. The rest, in the order they build on each
# other:
#
#     config.py      every tunable constant
#     screen.py      the frame buffers (first, see there), the display,
#                    colours and layout
#     gfx.py         buffer primitives, text, colour ramps, the glitch
#     thermistor.py  the coolant reading
#     link.py        the PC LINK: what the bridge sends, and what it asks
#     history.py     the graphs' rolling buckets
#     mouse.py       the mouse battery's drain, and the mouse row's two faces
#     rows.py        which mode the bottom header row is on
#     tear.py        which part of the screen a held button is tearing
#     header.py      the static screen, the coolant number and the pc panel
#     graphs.py      the two graphs, and the zoom level
#     controls.py    standby, the buttons, and the tear they drive
# =========================================================
import screen   # before anything else: it claims the frame buffers

import time

import controls
import history
import link
import mouse
import rows
import thermistor
from config import (BUCKET_MS, FINE_BUCKET_MS, GRAPH_PERIOD_MS, TICK_MS,
                    BUTTON_POLL_MS, EMA_ALPHA)
from graphs import draw_temp_graph, draw_power_graph
from header import draw_static_screen, draw_temperature, draw_pc_panel
from screen import (tft, temp_buf, pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H,
                    TEMP_BUF_SCREEN_X, TEMP_BUF_SCREEN_Y, TEMP_BUF_W, TEMP_BUF_H)


# =========================================================
# MAIN
# =========================================================
def main():
    draw_static_screen()

    shown = None

    now = time.ticks_ms()
    last_tick = now
    next_bucket_ms = time.ticks_add(now, BUCKET_MS)
    next_fine_bucket_ms = time.ticks_add(now, FINE_BUCKET_MS)
    next_graph_ms = now

    while True:
        link.poll_pc_link()

        now = time.ticks_ms()
        # Between two turns of this loop, so always a small number - unlike a
        # difference against whenever the PC last spoke, which may be days.
        elapsed = time.ticks_diff(now, last_tick)
        link.idle_ms += elapsed
        last_tick = now

        controls.poll_standby()
        rows.rotate(elapsed)
        mouse.track_drain(elapsed)

        # None is a thermistor that is not there. Nothing is carried over from
        # before it went: a number left on the display, or handed to the PC,
        # would be a frozen one, which a fan curve cannot tell from a steady
        # one. The PC series are still fed, so their graphs do not stop too.
        temp = thermistor.read_temperature()
        if temp is None:
            shown = None
        else:
            shown = temp if shown is None else shown + EMA_ALPHA * (temp - shown)
        thermistor.coolant_c = shown
        history.accumulate(temp)

        if not controls.standby and draw_temperature(shown):
            tft.blit_buffer(temp_buf, TEMP_BUF_SCREEN_X, TEMP_BUF_SCREEN_Y,
                            TEMP_BUF_W, TEMP_BUF_H)

        if not controls.standby and draw_pc_panel():
            tft.blit_buffer(pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H)

        now = time.ticks_ms()
        if time.ticks_diff(now, next_bucket_ms) >= 0:
            history.close_bucket()
            next_bucket_ms = time.ticks_add(next_bucket_ms, BUCKET_MS)
            if time.ticks_diff(now, next_bucket_ms) >= 0:   # fell behind
                next_bucket_ms = time.ticks_add(now, BUCKET_MS)

        if time.ticks_diff(now, next_fine_bucket_ms) >= 0:
            history.close_fine_bucket()
            next_fine_bucket_ms = time.ticks_add(next_fine_bucket_ms, FINE_BUCKET_MS)
            if time.ticks_diff(now, next_fine_bucket_ms) >= 0:   # fell behind
                next_fine_bucket_ms = time.ticks_add(now, FINE_BUCKET_MS)
        # The timer is advanced even while dark, so it cannot fall so far
        # behind that ticks_diff stops meaning anything.
        if time.ticks_diff(now, next_graph_ms) >= 0:
            if not controls.standby:
                history.push_live()
                try:
                    draw_temp_graph()
                    draw_power_graph()
                finally:
                    history.pop_live()
            next_graph_ms = time.ticks_add(time.ticks_ms(), GRAPH_PERIOD_MS)

        # The tick's wait, in slices, with the buttons looked at between them:
        # a hold is timed, and its bar drawn, a good deal finer than a tick.
        waited = 0
        while waited < TICK_MS:
            time.sleep_ms(BUTTON_POLL_MS)
            waited += BUTTON_POLL_MS
            controls.poll_buttons()
            controls.animate()


# Imported by firmware/main.py on the device, which then calls main(), and by
# tools/render_preview.py on the desktop, which must not fall into the loop.
# Running the file directly still runs the display.
if __name__ == "__main__":
    main()
