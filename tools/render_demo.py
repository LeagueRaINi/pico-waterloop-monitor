#!/usr/bin/env python3
"""
Render docs/demo.gif: the display running, straight from the firmware.

Same arrangement as render_preview.py - the real firmware modules and ST7789
driver, with only the hardware stubbed - but where that draws one frame, this
runs monitor.main(), the actual main loop, on a simulated clock. Synthetic PC data
arrives once a second, the coolant wanders, and the buttons are pressed on a
script. A strip under the panel shows which button is held.

It plays in real time, and the row is pinned by the first press and only
handed back to the rotation by the last, so everything that changes on screen
is a button doing it - apart from the numbers and the graphs.

Usage:
    pip install pillow
    python tools/render_demo.py [output.gif]
"""
import random
import sys
import time
from pathlib import Path

import render_preview as rp  # first: shims the hardware and imports the firmware
from PIL import Image, ImageDraw

import controls
import link
import mouse
import screen
import thermistor

m = rp.monitor
cap = rp.capture

# What the strip calls each button, in key order. The fourth only wakes.
BUTTON_NAMES = ("ZOOM", "SLEEP", "ROW", "WAKE")
ZOOM, SLEEP, ROW, WAKE = range(4)

# (at ms, held for ms, button). Holds run past BUTTON_HOLD_MS, as a hand
# would. Each mode gets a couple of seconds to be read before the next press,
# and the mouse long enough to show its battery's time left and go back.
PRESSES = (
    (1_000, 900, ROW),        # stop rotating: pinned to the pump
    (3_500, 900, ROW),        # FPS
    (6_000, 900, ROW),        # frame time
    (8_500, 900, ROW),        # the mouse, which glitches over to its time left
    (17_000, 900, ZOOM),      # 15 minutes
    (19_500, 900, ZOOM),      # 5
    (22_000, 900, ZOOM),      # 30 seconds: the graphs visibly scroll
    (28_000, 1_200, SLEEP),   # dark
    (31_500, 300, WAKE),      # any button wakes it
    (34_500, 900, ZOOM),      # back to the full 30 minutes
    (37_000, 900, ROW),       # and back to rotating, which loops to the start
)
END_MS = 40_500               # under ROW_ROTATE_MS after that, so it never rotates

# The battery is low, and the Pico has already learned how fast it goes.
BATTERY = 18
MINUTES_LEFT = 250

FRAME_STEP_MS = 50            # fine enough for every frame of a glitch

SCALE = 2
STRIP_H = 24                  # before scaling, like the panel


def rgb(c565):
    """A panel colour as the panel shows it, RGB565 and all."""
    return ((c565 >> 11 & 31) * 255 // 31, (c565 >> 5 & 63) * 255 // 63, (c565 & 31) * 255 // 31)


BG, DIM, EDGE, LIT = rgb(screen.BG), rgb(screen.TEXT_DIM), rgb(screen.GRID), rgb(screen.PUMP_COL)


class Done(Exception):
    pass


class Key:
    """A tft_buttons key, pressed according to PRESSES."""

    def __init__(self, index):
        self.index = index

    def value(self):
        return 0 if held() == self.index else 1


clock = 0
start_ms = 1_000_000


def now():
    return clock - start_ms


def held():
    for at, length, index in PRESSES:
        if at <= now() < at + length:
            return index
    return -1


# ---- synthetic PC ---------------------------------------------------------------
pc = {}


def walk(key, lo, hi, step):
    pc[key] = max(lo, min(hi, pc[key] + random.uniform(-1, 1) * step))
    return pc[key]


def send_pc_line():
    cpu = walk("cpu", 40, 88, 2.5)
    gpu = walk("gpu", 38, 80, 1.5)
    cpu_w = walk("cpu_w", 30, 170, 12)
    gpu_w = walk("gpu_w", 40, 250, 15)
    fps = walk("fps", 120, 190, 6)
    link.handle_line("T,{:.1f},{:.1f},{:d},{:.0f},{:.0f},{:.0f},-,-,{:.1f},G,1600,{:d},-,4000".format(
        cpu, gpu, int(walk("pump", 1500, 1580, 8)), cpu_w, gpu_w,
        fps, 1000 / fps, BATTERY))


coolant = [0.0]


def read_temperature():
    coolant[0] += random.uniform(-0.015, 0.02)
    return coolant[0]


# ---- frames ------------------------------------------------------------------------
frames = []                   # (image, duration ms)
waking = [False]


def text(im, string, x, y, colour, font=screen.font_small):
    """The panel's own bitmap font, so the strip looks like part of it."""
    px = im.load()
    per_row = (font.WIDTH + 7) // 8
    for k, ch in enumerate(string):
        glyph = (ord(ch) - font.FIRST) * per_row * font.HEIGHT
        for row in range(font.HEIGHT):
            for col in range(font.WIDTH):
                if font.FONT[glyph + row * per_row + col // 8] >> (7 - col % 8) & 1:
                    px[x + k * font.WIDTH + col, y + row] = colour


def strip(pressed):
    im = Image.new("RGB", (cap.w, STRIP_H), BG)
    draw = ImageDraw.Draw(im)
    width = cap.w // len(BUTTON_NAMES)
    for i, name in enumerate(BUTTON_NAMES):
        x0, y0, x1, y1 = i * width + 6, 3, (i + 1) * width - 7, STRIP_H - 4
        lit = i == pressed
        draw.rectangle((x0, y0, x1, y1), fill=LIT if lit else BG, outline=LIT if lit else EDGE)
        text(im, name, (x0 + x1 + 1 - len(name) * 8) // 2, (y0 + y1 + 1 - 8) // 2,
             BG if lit else DIM)
    return im


def snapshot():
    dark = controls.standby or waking[0]
    im = Image.new("RGB", (cap.w, cap.h + STRIP_H), BG)
    im.paste(Image.new("RGB", (cap.w, cap.h)) if dark else rp.panel(), (0, 0))
    im.paste(strip(held()), (0, cap.h))
    frames.append((im.resize((im.width * SCALE, im.height * SCALE), Image.NEAREST), now()))


next_frame = [0]
next_line = [0]


def sleep_ms(ms):
    global clock
    clock += ms
    if now() >= next_line[0]:
        send_pc_line()
        next_line[0] += 1_000
    if now() >= next_frame[0]:
        snapshot()
        next_frame[0] = now() + FRAME_STEP_MS
    if now() >= END_MS:
        raise Done


def leave_standby(original=controls.leave_standby):
    # The backlight comes on at the end of this, after the redraw.
    waking[0] = True
    try:
        original()
    finally:
        waking[0] = False


def to_gif(out):
    """
    One palette for every frame, so colours do not shift between them, and
    each frame shown for as long as the simulated clock ran until the next.
    """
    colours = set()
    for im, _ in frames:
        colours.update(c for _, c in im.getcolors(maxcolors=1 << 16))
    if len(colours) > 256:
        sys.exit(f"{len(colours)} colours: more than a GIF palette holds")
    palette = Image.new("P", (1, 1))
    flat = [v for c in sorted(colours) for v in c]
    palette.putpalette(flat + [0] * (768 - len(flat)))
    images = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im, _ in frames]
    times = [t for _, t in frames] + [END_MS]
    images[0].save(out, save_all=True, append_images=images[1:],
                   duration=[b - a for a, b in zip(times, times[1:])], loop=0, optimize=True)


def main():
    global clock
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else rp.REPO_ROOT / "docs" / "demo.gif"

    coolant[0] = rp.seed()
    mouse.drain_rate = BATTERY * 60 / MINUTES_LEFT
    random.seed(7)
    pc.update(cpu=link.pc_cpu, gpu=link.pc_gpu, cpu_w=link.pc_cpu_w, gpu_w=link.pc_gpu_w,
              fps=link.pc_fps, pump=link.pc_pump)

    clock = start_ms
    time.ticks_ms = lambda: clock
    time.sleep_ms = sleep_ms
    controls.wake_keys = tuple(Key(i) for i in range(len(BUTTON_NAMES)))
    thermistor.read_temperature = read_temperature
    controls.leave_standby = leave_standby
    send_pc_line()
    next_line[0] = 1_000

    try:
        m.main()
    except Done:
        pass

    out.parent.mkdir(parents=True, exist_ok=True)
    to_gif(out)
    print(f"wrote {out}: {len(frames)} frames, {END_MS / 1000:.1f} s, "
          f"{out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
