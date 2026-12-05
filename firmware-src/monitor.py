# =========================================================
# THE DISPLAY PROGRAM
#
# This file is not copied to the Pico as it is. tools/build_firmware.py
# compiles it to firmware/monitor.mpy, and firmware/main.py imports that:
# compiling 75 KB of source on the Pico itself took most of the heap for a
# moment, and the program had grown to where that moment no longer fit.
# Edit here, then run the build script; CI fails if the two disagree.
#
# FRAME BUFFERS - BEFORE ANYTHING ELSE
#
# These three are most of the memory this program asks for, and the graph
# buffer is a single 46 KB block. The display driver and fonts imported
# below take a large bite of their own, after which there can be 46 KB free
# and no 46 KB *hole*. So they are claimed here, first, while the heap is as
# empty and as unbroken as it is ever going to be.
#
# The sizes are the layout's: width x height x 2 bytes of RGB565. They are
# restated rather than computed because the layout is defined further down,
# and they are checked against it there - a layout change that forgets these
# stops at boot saying so, instead of drawing past the end of a buffer.
# =========================================================
import gc

gc.collect()
graph_buf = bytearray(304 * 76 * 2)
pc_buf    = bytearray(200 * 58 * 2)
temp_buf  = bytearray(88 * 40 * 2)

import math
import micropython
import sys
import random
import time
from array import array
from machine import ADC

import st7789.st7789py as st7789
import st7789.config.tft_config as tft_config

import st7789.romfonts.vga1_8x8 as font_small
import st7789.romfonts.vga2_16x16 as font_med
import st7789.romfonts.vga2_bold_16x32 as font_big

# =========================================================
# THERMISTOR CONFIG
# =========================================================
ADC_PIN = 26
R_FIXED = 10_000
VCC     = 3.3
R0      = 10_000
T0      = 298.15
B       = 3435

ADC_OVERSAMPLE = 16     # ADC reads averaged per sample
EMA_ALPHA      = 0.25   # smoothing of the displayed coolant number

# What a reading has to be inside to be believed - the same bounds the bridge
# applies before publishing one. An open thermistor works out to about -90 C
# and a shorted one to several hundred, and neither is a temperature.
COOLANT_MIN_C  = -50
COOLANT_MAX_C  = 150

adc = ADC(ADC_PIN)

# =========================================================
# DISPLAY
# =========================================================
tft = tft_config.config(3)
W   = tft.width          # 320
H   = tft.height         # 240

# =========================================================
# COLORS
# =========================================================
BG         = st7789.color565(8, 10, 14)
PANEL      = st7789.color565(18, 22, 30)
GRID       = st7789.color565(28, 34, 42)
TEXT_DIM   = st7789.color565(130, 140, 150)
TEXT_BRIGHT= st7789.color565(215, 225, 235)
PUMP_COL   = st7789.color565(90, 200, 255)
COLD       = st7789.color565(80, 180, 255)
NORMAL     = st7789.color565(0, 220, 180)
HOT        = st7789.color565(255, 140, 60)
CRIT       = st7789.color565(255, 70, 70)
CPU_COL    = st7789.color565(255, 120, 90)
GPU_COL    = st7789.color565(150, 130, 255)
# The frame-metric rows. A colour of their own, so a glance at the bottom row
# says whether it is showing the loop or the game without reading the label.
FPS_COL    = st7789.color565(140, 220, 130)
# The mouse row: neither the loop nor the game, so a colour that is neither's.
MOUSE_COL  = st7789.color565(235, 130, 200)
# Muted variants for the temperature panel, where coolant is the subject and
# the silicon is context. On the power panel they are the subject, so they
# keep their full-strength colours there.
CPU_MUTED  = st7789.color565(150, 70, 52)
GPU_MUTED  = st7789.color565(88, 76, 150)
STALE      = st7789.color565(90, 96, 105)

# =========================================================
# TIMEBASE  —  30 minute rolling window
#
# Sampling stays fast so the big number reacts, but samples are averaged into
# BUCKET_SECONDS-wide buckets; one bucket is one plotted point.
# =========================================================
WINDOW_SECONDS  = 30 * 60                            # 1800 s of history
HISTORY_POINTS  = 180                                # points across the graph
BUCKET_SECONDS  = WINDOW_SECONDS / HISTORY_POINTS    # 10 s per point
BUCKET_MS       = int(BUCKET_SECONDS * 1000)

# A dedicated 1-second-bucket buffer backs the shortest zoom level - the
# 10-second coarse buckets above would give it only 3 points across 30
# seconds, not enough to look like anything but straight lines. The other
# three levels are trailing slices of the coarse buffer above; no reason to
# pay for finer resolution than 5 or 15 or 30 minutes actually needs.
FINE_BUCKET_SECONDS = 1
FINE_BUCKET_MS      = int(FINE_BUCKET_SECONDS * 1000)
FINE_WINDOW_SECONDS = 60                                  # headroom over the 30 s level
FINE_POINTS         = int(FINE_WINDOW_SECONDS / FINE_BUCKET_SECONDS)   # 60 points

# (duration, bucket width, label) for what the zoom button cycles through.
ZOOM_LEVELS = (
    (WINDOW_SECONDS, BUCKET_SECONDS, "30m"),
    (15 * 60,        BUCKET_SECONDS, "15m"),
    (5 * 60,         BUCKET_SECONDS, "5m"),
    (30,             FINE_BUCKET_SECONDS, "30s"),
)
ZOOM_POINTS = tuple(max(2, int(d / b)) for d, b, _ in ZOOM_LEVELS)
ZOOM_LABELS = tuple(label for _, _, label in ZOOM_LEVELS)
ZOOM_FINE   = tuple(b == FINE_BUCKET_SECONDS for _, b, _ in ZOOM_LEVELS)

SAMPLE_PERIOD   = 0.25          # ADC / big number update period
_TICK_MS        = int(SAMPLE_PERIOD * 1000)
GRAPH_PERIOD_MS = 2000          # graph panel redraw period
PC_TIMEOUT_MS   = 8000          # no serial data for this long -> "NO DATA"
STANDBY_AFTER_MS = 5 * 60 * 1000    # dark after this long unlinked; 0 disables
ROW_ROTATE_MS   = 8000          # bottom row's time on each mode; 0 = button only
ROTATING_MS     = 1500          # how long ROTATING stays in the row once it is so
BUTTON_POLL_MS  = 25            # how often the buttons are looked at
BUTTON_HOLD_MS  = 600           # how long one is held before it does its job
BUTTON_WAKE_MS  = 100           # how long one is held to wake a dark panel
BUTTON_RELEASE_MS = 100         # how long one reads released before it is let go
MOUSE_INFO_MS   = 3000          # mouse row: DPI / rate / level this long, then
MOUSE_LEFT_MS   = 3000          # the battery's time left this long, and back
GLITCH_MS       = 400           # the corrupted handover between the two
GLITCH_STEPS    = 8             # frames in it

# =========================================================
# LAYOUT (320 x 240)
# =========================================================
TEMP_X, TEMP_Y     = 8, 8
TEMP_BUF_W         = 88         # big number + degree marker, no trend arrow
TEMP_BUF_H         = 40
TEMP_INSET_Y       = 4
TEMP_BUF_SCREEN_X  = TEMP_X
TEMP_BUF_SCREEN_Y  = TEMP_Y - TEMP_INSET_Y

LABEL_X, LABEL_Y   = 10, 48     # static "COOLANT" caption

# CPU / GPU / PUMP readouts in three columns: label, temperature, watts.
# There is no separate link indicator - when PC data goes stale every row
# greys out, which says the same thing.
#
# Values are right-aligned in fixed-width fields so the digits line up down
# the column, which is what sets the widths below: four characters for the
# middle column to fit a pump RPM, three for watts. Temperatures are whole
# degrees here; only the big coolant number keeps its decimal.
#
# The inter-column gaps are trimmed to the minimum that still keeps each
# group legible (down to 1px around the single-character units, which carry
# a colour change of their own to separate them) so the row's right edge
# lands in the same place the graphs below do, instead of running to the
# physical screen edge.
PC_X, PC_Y         = 112, 6
PC_BUF_W           = 200
PC_BUF_H           = 58
PC_COL_VALUE       = 66         # temperature
PC_COL_VALUE_UNIT  = 131
PC_COL_WATTS       = 143
PC_COL_WATTS_UNIT  = 192
# The pump row has no watts, so its reading is right-aligned on the same edge
# the watts unit gives the two rows above instead of sharing the temperature
# column: a 4-digit RPM starting there would leave 2px between it and the
# 4-character "PUMP", which reads as one word.
PC_COL_PUMP        = 110
PC_COL_PUMP_UNIT   = 176
PC_UNIT_DY         = 4          # centres the 8px unit against the 16px value
PC_ROW_Y           = (0, 21, 42)
PUMP_MIN_RPM       = 300        # below this the pump is considered stalled
MOUSE_BATT_LOW     = 20         # percent: at or below this the level turns warm
MOUSE_BATT_CRIT    = 10         # and at or below this, red
# How long the mouse's battery has left, worked out here - see _track_drain.
MOUSE_LEFT_SHOW_MIN = 5 * 60    # below this many minutes it takes turns in the row
MOUSE_LEFT_CRIT_MIN = 60        # and below this, it is red
DRAIN_MIN_DROP     = 3          # percent fallen before a rate is believed

# The bottom row cycles (see ROW_PUMP and friends). Every mode right-aligns on
# the same 200px edge the two rows above do, so the column does not jump as it
# cycles.
#
# The frame time needs five characters where an RPM needs four ("999.9"), and
# a two-character unit where the others have three - so it gets its own pair,
# shifted left by exactly the character it gained and the one its unit lost.
PC_COL_FRAME       = 102
PC_COL_FRAME_UNIT  = 184

GRAPH_X            = 8          # matches the coolant number's left edge
GRAPH_W            = 304        # both margins are 8px, same as the PC panel's right edge
# One graph for every temperature, one for power.
G1_Y,  G1_H        = 72,  76    # coolant + cpu + gpu, dual scale
G2_Y,  G2_H        = 160, 74    # cpu + gpu power

# =========================================================
# HISTORY
# One entry per bucket, oldest first, newest last.  An entry may be None,
# meaning "no data for that bucket" - the graph breaks the line there instead
# of inventing a value.  Every series shares the same bucket clock, so a given
# index is the same moment in time on both graphs.
# =========================================================
class Series:
    """
    A rolling window of bucket averages, plus the bucket being filled.

    `hist` is a packed `array('f')`, not a list - each entry costs 4 bytes
    instead of a boxed float object's ~20, which is what makes the second,
    finer-grained history buffer for the zoomed-in view affordable. Arrays
    cannot hold `None`, so a missing bucket is NaN instead; every reader
    of `hist` treats `v != v` (true only for NaN) as "no data here". This
    MicroPython build's array has no `.pop()` at all (confirmed on the
    actual device, not just from the docs) - trimming is a slice
    assignment to an empty array instead, which it does support.
    """

    __slots__ = ("hist", "_total", "_count", "_max")

    def __init__(self, max_points=HISTORY_POINTS):
        self.hist = array("f")
        self._total = 0.0
        self._count = 0
        self._max = max_points

    def add(self, value):
        if value is not None:
            self._total += value
            self._count += 1

    def _bucket_avg(self):
        return (self._total / self._count) if self._count else float("nan")

    def close(self):
        """Commit the open bucket to history and start a fresh one."""
        self.hist.append(self._bucket_avg())
        excess = len(self.hist) - self._max
        if excess > 0:
            self.hist[0:excess] = array("f")
        self._total = 0.0
        self._count = 0

    def push_live(self):
        """
        Temporarily append the still-open bucket so the graphs move between
        bucket boundaries instead of freezing for a whole bucket at a time.

        `hist` is allowed to run one over the cap - trimming it would
        discard a real bucket that pop_live() could not put back.  The
        plotter just lets the oldest point fall off the left edge.
        """
        self.hist.append(self._bucket_avg())

    def pop_live(self):
        if self.hist:
            self.hist[-1:] = array("f")


loop_s  = Series()      # coolant, from the thermistor
cpu_s   = Series()      # cpu hotspot
gpu_s   = Series()      # gpu hotspot
cpu_w_s = Series()      # cpu package power
gpu_w_s = Series()      # gpu board power

ALL_SERIES = (loop_s, cpu_s, gpu_s, cpu_w_s, gpu_w_s)

# Same five, at FINE_BUCKET_SECONDS resolution, for the shortest zoom level.
loop_fine  = Series(FINE_POINTS)
cpu_fine   = Series(FINE_POINTS)
gpu_fine   = Series(FINE_POINTS)
cpu_w_fine = Series(FINE_POINTS)
gpu_w_fine = Series(FINE_POINTS)

ALL_FINE_SERIES = (loop_fine, cpu_fine, gpu_fine, cpu_w_fine, gpu_w_fine)

# latest values from the PC bridge
pc_cpu       = None
pc_gpu       = None
pc_pump      = None    # pump RPM, off the CPU fan header
pc_cpu_w     = None
pc_gpu_w     = None
# Frame metrics for whatever is rendering on the PC, from HWiNFO's PresentMon
# capture. All None when nothing is - the bridge does not invent a frame rate
# for an idle desktop, and neither does this.
pc_fps       = None    # current, frames per second
pc_frame_ms  = None    # frame time, milliseconds
pc_bound     = None    # "C" or "G": which of the two is holding frames back
# What the mouse says about itself, when the bridge is asking one. None when
# it is not, or the mouse is asleep - which is most of the time nobody is at
# the desk.
pc_dpi        = None   # DPI of the stage in use
pc_mouse_batt = None   # battery, percent
pc_mouse_chg  = False  # on its cable, charging
pc_mouse_hz   = None   # polling rate
pc_last_ms   = None

# =========================================================
# OFF-SCREEN BUFFERS (RGB565, big-endian)
# The two graph panels share one buffer: same width, so the shorter panel is
# exactly the first G2_H rows of it.  Each is drawn and blitted in turn.
#
# Allocated at the very top of the file - see there for why - and held to the
# layout here.
# =========================================================
if (len(temp_buf) != TEMP_BUF_W * TEMP_BUF_H * 2
        or len(pc_buf) != PC_BUF_W * PC_BUF_H * 2
        or len(graph_buf) != GRAPH_W * max(G1_H, G2_H) * 2):
    raise ValueError("the frame buffers at the top of monitor.py no longer match the layout")

_G1_BYTES = GRAPH_W * G1_H * 2
_G2_BYTES = GRAPH_W * G2_H * 2

# =========================================================
# LOW-LEVEL BUFFER PRIMITIVES
#
# Buffers are RGB565 big-endian, which is what the panel wants off the wire.
# The RP2040 is little-endian, so one 16-bit store of a byte-swapped value
# does what two byte stores did - hence the ((lo << 8) | hi) shuffling below.
#
# They are viper, and allocate nothing per call: a redraw touches tens of
# thousands of pixels, and both the bytecode and the garbage it would make
# dominate everything else the firmware does. Viper takes at most four
# arguments, so anything wanting more is handed a preallocated array.
# =========================================================
@micropython.viper
def _fill16(buf: ptr16, start: int, count: int, color: int):
    """`count` pixels from pixel index `start`."""
    value = ((color & 0xFF) << 8) | ((color >> 8) & 0xFF)
    i = start
    end = start + count
    while i < end:
        buf[i] = value
        i = i + 1


@micropython.viper
def _stride16(buf: ptr16, start: int, count: int, packed: int):
    """`count` pixels from `start`, one every `packed >> 16` pixels."""
    stride = packed >> 16
    color = packed & 0xFFFF
    value = ((color & 0xFF) << 8) | ((color >> 8) & 0xFF)
    i = start
    n = count
    while n > 0:
        buf[i] = value
        i = i + stride
        n = n - 1


def _buf_fill(buf, color, nbytes=None):
    if nbytes is None:
        nbytes = len(buf)
    _fill16(buf, 0, nbytes >> 1, color)


def _buf_hline(buf, x, y, length, color, buf_w, buf_h):
    if not (0 <= y < buf_h):
        return
    x0 = x if x > 0 else 0
    x1 = x + length
    if x1 > buf_w:
        x1 = buf_w
    if x0 >= x1:
        return
    _fill16(buf, y * buf_w + x0, x1 - x0, color)


def _buf_vrun(buf, x, y0, y1, color, buf_w, buf_h):
    """Fill the vertical span y0..y1 (inclusive) of column x."""
    if not (0 <= x < buf_w):
        return
    if y0 < 0:
        y0 = 0
    if y1 > buf_h - 1:
        y1 = buf_h - 1
    if y0 > y1:
        return
    _stride16(buf, y0 * buf_w + x, y1 - y0 + 1, (buf_w << 16) | color)


# bw, bh, x, y, fw, fh, bytes_per_row, glyph offset, fg, bg (-1 transparent)
_GLYPH_META = array('i', bytearray(10 * 4))


@micropython.viper
def _glyph16(buf: ptr16, font_data: ptr8, meta: ptr32):
    buf_w = int(meta[0])
    buf_h = int(meta[1])
    x = int(meta[2])
    y = int(meta[3])
    fw = int(meta[4])
    fh = int(meta[5])
    bytes_per_row = int(meta[6])
    offset = int(meta[7])
    fg = int(meta[8])
    bg = int(meta[9])

    fg_value = ((fg & 0xFF) << 8) | ((fg >> 8) & 0xFF)
    bg_value = ((bg & 0xFF) << 8) | ((bg >> 8) & 0xFF)

    row = 0
    while row < fh:
        py = y + row
        if py >= 0:
            if py < buf_h:
                base = py * buf_w
                row_offset = offset + row * bytes_per_row
                col = 0
                while col < fw:
                    px = x + col
                    if px >= 0:
                        if px < buf_w:
                            bits = int(font_data[row_offset + (col >> 3)])
                            if (bits >> (7 - (col & 7))) & 1:
                                buf[base + px] = fg_value
                            elif bg >= 0:
                                buf[base + px] = bg_value
                    col = col + 1
        row = row + 1


def _buf_text(buf, font, string, x, y, fg, bg, buf_w, buf_h):
    """
    Render a fixed-width font into the buffer.
    Font format: WIDTH, HEIGHT, FIRST, LAST, FONT = memoryview of all glyph bitmaps.
    Bitmap: each glyph is stored row-major, each byte = 8 horizontal pixels (MSB left).
    """
    fw = font.WIDTH
    fh = font.HEIGHT
    first = font.FIRST
    last = font.LAST
    bytes_per_row = (fw + 7) // 8
    bytes_per_glyph = bytes_per_row * fh
    font_data = font.FONT          # memoryview

    meta = _GLYPH_META
    meta[0] = buf_w
    meta[1] = buf_h
    meta[3] = y
    meta[4] = fw
    meta[5] = fh
    meta[6] = bytes_per_row
    meta[8] = fg
    meta[9] = -1 if bg is None else bg

    cx = x
    for ch in string:
        code = ord(ch)
        if first <= code <= last:
            meta[2] = cx
            # An offset into the whole table, rather than slicing the glyph
            # out: the slice was a fresh memoryview per character.
            meta[7] = (code - first) * bytes_per_glyph
            _glyph16(buf, font_data, meta)
        # An undefined character just advances the width.
        cx += fw


def _buf_text_halo(buf, font, string, x, y, fg, halo, buf_w, buf_h):
    """
    Text with a 1px halo instead of an opaque backing rectangle.

    Labels are drawn after the traces, so a line crossing one would
    otherwise tangle with the glyph strokes and leave neither readable. A
    halo touches only the pixels immediately around each stroke - four
    extra glyph draws (offset up/down/left/right, transparent background)
    before the real one - rather than blanking a whole rectangle that
    would sit there whether or not a trace was actually underneath.
    """
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        _buf_text(buf, font, string, x + dx, y + dy, halo, None, buf_w, buf_h)
    _buf_text(buf, font, string, x, y, fg, None, buf_w, buf_h)

# =========================================================
# COLOUR HELPERS
# =========================================================
def lerp(a, b, t):
    return int(a + (b - a) * t)


def lerp_color(c1, c2, t):
    r = lerp((c1 >> 11) & 0x1F, (c2 >> 11) & 0x1F, t)
    g = lerp((c1 >> 5)  & 0x3F, (c2 >> 5)  & 0x3F, t)
    b = lerp(c1 & 0x1F,         c2 & 0x1F,         t)
    return (r << 11) | (g << 5) | b


def temp_color(temp):
    """Colour ramp for the coolant loop (roughly 20 .. 45 C)."""
    if temp <= 25:
        return COLD
    if temp <= 35:
        return lerp_color(COLD, NORMAL, (temp - 25) / 10)
    return lerp_color(NORMAL, HOT, min((temp - 35) / 10, 1.0))


def pc_temp_color(temp):
    """Colour ramp for silicon temperatures (roughly 40 .. 95 C)."""
    if temp <= 55:
        return NORMAL
    if temp <= 80:
        return lerp_color(NORMAL, HOT, (temp - 55) / 25)
    return lerp_color(HOT, CRIT, min((temp - 80) / 12, 1.0))



# =========================================================
# THERMISTOR
# =========================================================
def read_ntc_resistance():
    raw = 0
    for _ in range(ADC_OVERSAMPLE):
        raw += adc.read_u16()
    raw /= ADC_OVERSAMPLE
    vout = (raw / 65535) * VCC
    vout = max(0.001, min(VCC - 0.001, vout))
    return (R_FIXED * vout) / (VCC - vout)


def resistance_to_celsius(r):
    if r <= 0:
        return None
    inv_t = (1.0 / T0) + (1.0 / B) * math.log(r / R0)
    return (1.0 / inv_t) - 273.15


def read_temperature():
    """Coolant in celsius, or None when the divider is not reading a thermistor."""
    celsius = resistance_to_celsius(read_ntc_resistance())
    if celsius is None or not (COOLANT_MIN_C <= celsius <= COOLANT_MAX_C):
        return None
    return celsius


# The last smoothed reading, exactly the number on the display, or None while
# there is not one. Module level because the PC asks for it - see ?W below -
# and what a fan curve wants is the smoothed figure, not a raw sample that
# jitters by a tenth either way.
coolant_c = None

# =========================================================
# PC LINK
#
# The Pico has no network, but it is plugged into the PC for power and
# MicroPython exposes that USB port as a serial console.  While this script is
# running it owns stdin, so the PC-side bridge can just write lines to it:
#
#     T,<cpu>,<gpu>,<pump>,<cpuW>,<gpuW>,<fps>,<low>,<high>,<frameMs>,<bound>,
#       <dpi>,<mouseBatt>,<mouseChg>,<mouseHz>\n
#         e.g.  "T,64.5,71.0,1532,142,318,144,98,171,6.9,G,1600,87,-,4000"
#               "T,-,71.0,-,-,318"
#
# CPU and GPU are hotspot temperatures, pump is RPM off the CPU fan header,
# and the next two are CPU package power and GPU board power in watts.
#
# The next five are frame metrics for whatever is rendering on the PC, which
# the bottom row of the header takes turns between: the current frame rate,
# its 1% low and 99th percentile (sent, but no longer shown here), the frame
# time in milliseconds, and "C" or "G" for which of the two is holding frames
# back ("-" for neither, which is what a frame cap or vsync looks like).
#
# The last four are the mouse, from a bridge that has been asked to read
# one: the DPI in use, the battery level in percent, "C" while it is
# charging, and the polling rate in hertz.
#
# "-" (or anything unparsable) means that sensor is unavailable.  Trailing
# fields may be missing entirely, so an older bridge still works - one that
# stops at <gpuW> simply leaves the frame modes showing dashes.
#
# The updater asks one question, so that an update with nothing to send need
# not stop this script to find that out. A match means the device already
# holds those files, and it is left running - the graphs live in RAM, and a
# soft reset would empty them.
#
#     ?M      ->   M,<sha256 of the deploy record>   or   M,-
#
# The bridge asks the other one every round, so that Windows can have the
# water temperature the thermistor is measuring - nothing else on the PC can
# see it - and drive the radiator fans off the loop rather than off silicon.
# Asking, rather than sending it unprompted, keeps the link silent for a
# bridge too old to want it, and keeps this out of the updater's replies.
#
#     ?W      ->   W,<celsius>                        or   W,-
# =========================================================
DEPLOY_RECORD = "/.pico-deploy"

# The longest line the bridge can send, with room to spare: every field at its
# widest comes to 69 characters. Anything longer is treated as a runaway and
# dropped to resync, so this has to grow whenever the protocol does.
RX_LINE_MAX = 96

_rx_line = ""
_stdin_poll = None

try:
    import select
    _stdin_poll = select.poll()
    _stdin_poll.register(sys.stdin, select.POLLIN)
except Exception:
    _stdin_poll = None      # no serial link available; the rest still works


def _parse_field(parts, index, lo, hi):
    if len(parts) <= index:
        return None
    try:
        v = float(parts[index])
    except ValueError:
        return None
    if v < lo or v > hi:
        return None
    return v


def _parse_flag(parts, index, allowed):
    """One of `allowed`, or None - for the fields that carry a letter."""
    if len(parts) <= index:
        return None
    flag = parts[index].upper()
    return flag if flag in allowed else None


_deploy_id = None


def _hash_deploy_record():
    """
    sha256 of the deploy record, hex, or "-" if it cannot be read.

    Only the PC ever interprets this; the device just reports what it has.
    """
    try:
        import hashlib
        import binascii
    except ImportError:
        return "-"
    try:
        h = hashlib.sha256()
        f = open(DEPLOY_RECORD, "rb")
        try:
            buf = bytearray(256)
            mv = memoryview(buf)
            while True:
                n = f.readinto(buf)
                if not n:
                    break
                h.update(mv[:n])
        finally:
            f.close()
        return binascii.hexlify(h.digest()).decode()
    except (OSError, AttributeError):
        return "-"


def _handle_query(line):
    """
    Answer a question from the PC.

    The deploy id is computed once and kept: the record can only change via
    the REPL, and reaching the REPL stops this script anyway.  Neither answer
    counts as PC data, so neither wakes the panel or feeds the graphs.
    """
    global _deploy_id
    question = line[1:2].upper()
    if question == "W":
        sys.stdout.write(
            "W," + ("-" if coolant_c is None else "%.1f" % coolant_c) + "\n")
        return
    if question != "M":
        return
    if _deploy_id is None:
        _deploy_id = _hash_deploy_record()
    sys.stdout.write("M," + _deploy_id + "\n")


def _handle_line(line):
    global pc_cpu, pc_gpu, pc_pump, pc_cpu_w, pc_gpu_w, pc_last_ms, _idle_ms
    global pc_fps, pc_frame_ms, pc_bound
    global pc_dpi, pc_mouse_batt, pc_mouse_chg, pc_mouse_hz
    if line[:1] == "?":
        _handle_query(line)
        return
    parts = line.replace(",", " ").split()
    if len(parts) < 2 or parts[0].upper() != "T":
        return
    pc_cpu = _parse_field(parts, 1, -50, 150)
    pc_gpu = _parse_field(parts, 2, -50, 150)
    pc_pump = _parse_field(parts, 3, 0, 20000)
    pc_cpu_w = _parse_field(parts, 4, 0, 2000)
    pc_gpu_w = _parse_field(parts, 5, 0, 2000)
    pc_fps = _parse_field(parts, 6, 0, 9999)
    pc_frame_ms = _parse_field(parts, 9, 0, 1000)
    pc_bound = _parse_flag(parts, 10, ("C", "G"))
    pc_dpi = _parse_field(parts, 11, 1, 99999)
    pc_mouse_batt = _parse_field(parts, 12, 0, 100)
    pc_mouse_chg = _parse_flag(parts, 13, ("C",)) is not None
    pc_mouse_hz = _parse_field(parts, 14, 1, 99999)
    pc_last_ms = time.ticks_ms()
    _idle_ms = 0


def poll_pc_link():
    """Drain whatever is waiting on USB CDC and parse complete lines."""
    global _rx_line
    if _stdin_poll is None:
        return
    budget = 256
    while budget > 0 and _stdin_poll.poll(0):
        ch = sys.stdin.read(1)
        if not ch:
            break
        budget -= 1
        if ch == "\n" or ch == "\r":
            if _rx_line:
                try:
                    _handle_line(_rx_line)
                except Exception:
                    pass
                _rx_line = ""
        elif len(_rx_line) < RX_LINE_MAX:
            _rx_line += ch
        else:
            _rx_line = ""     # runaway line, resync


def pc_link_fresh():
    if pc_last_ms is None:
        return False
    return time.ticks_diff(time.ticks_ms(), pc_last_ms) < PC_TIMEOUT_MS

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
# checking again. `key2` steps the bottom header row (see ROW_PUMP and
# friends) and is one of the two top buttons - which of them has not been
# checked on hardware, so if it turns out to be the other one, swap the index
# rather than the wiring.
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
try:
    import st7789.config.tft_buttons as tft_buttons
    _wake_keys = tuple(getattr(tft_buttons.Buttons(), "key%d" % i) for i in range(4))
except Exception:
    _wake_keys = ()          # no buttons wired; the PC link still wakes it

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

_standby = False
# Counted up by the main loop and zeroed whenever the PC speaks, rather than
# measured against ticks_ms.  time.ticks_diff is only meaningful for about six
# days, and a Pico on standby USB power outlives that easily.
_idle_ms = 0

_zoom_level = 0   # index into ZOOM_LEVELS/ZOOM_POINTS/ZOOM_LABELS; 0 = full window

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
# These index `_ROW_DRAW`, which is what actually draws them and is what says
# how many there are - so a mode added there needs a name here, in the same
# order, and a line in `_row_has_data`.
ROW_PUMP      = 0   # pump RPM
ROW_FPS       = 1   # current frame rate, and what is limiting it
ROW_FRAME     = 2   # frame time in milliseconds
ROW_MOUSE     = 3   # mouse DPI, polling rate and battery level
# What the notice calls each of them, and what monitor_settings.py may.
_ROW_NAMES = ("PUMP", "FPS", "FRAME", "MOUSE")

# What the row steps through by itself, in this order, ROW_ROTATE_MS apiece.
# A mode with nothing to show is passed over, so with no game running and no
# mouse being read this is the pump and nothing else - see _rotate_row. The
# button reaches every mode whatever is listed here.
ROW_ROTATION = (ROW_PUMP, ROW_FPS, ROW_FRAME, ROW_MOUSE)

# One Pico's own choice of both, in a `monitor_settings.py` at the root of its
# filesystem - which a deploy leaves alone, since it did not put it there:
#
#     ROW_ROTATION = ("FPS", "MOUSE")
#     ROW_ROTATE_MS = 8000
#
# Names it does not know are skipped, and a file that does not even run is
# ignored, rather than either stopping the display at boot; a list with no
# name it knows leaves the rotation as above.
try:
    import monitor_settings
except Exception:
    monitor_settings = None
if monitor_settings is not None:
    ROW_ROTATE_MS = getattr(monitor_settings, "ROW_ROTATE_MS", ROW_ROTATE_MS)
    _wanted = tuple(_ROW_NAMES.index(str(name).upper())
                    for name in getattr(monitor_settings, "ROW_ROTATION", ())
                    if str(name).upper() in _ROW_NAMES)
    if _wanted:
        ROW_ROTATION = _wanted

# Rotating by itself, or pinned to one mode by the button.
_row_auto = ROW_ROTATE_MS > 0
_row_mode = ROW_ROTATION[0] if _row_auto else ROW_PUMP
_row_slot = 0       # where in ROW_ROTATION the rotation has got to
# How long the mode on screen has had. Counted up by the main loop rather than
# measured against ticks_ms, for the reason _idle_ms is.
_row_dwell_ms = 0

# What a held button is about to change, torn as badly as the hold has got,
# and then healing over GLITCH_MS once it has acted or been let go. The
# drawing code asks _torn() whether its part of the screen is torn.
TEAR_ROW    = 1     # the bottom header row
TEAR_GRAPHS = 2     # both graphs
TEAR_HEADER = 4     # the coolant number and the CPU / GPU rows
GLITCH_MAX  = GLITCH_STEPS // 2
# What each button tears: zoom the graphs, sleep everything, the row its row.
_BUTTON_TEARS = (TEAR_GRAPHS, TEAR_ROW | TEAR_GRAPHS | TEAR_HEADER, TEAR_ROW)
_tear_what = 0
_tear_level = 0
_settle_ms = 0          # time left of the tear healing
_row_banner_ms = 0      # time left of ROTATING in the row

# Set when standby was entered by the sleep-now button rather than the idle
# timeout - see leave_standby's use of it below.
_manual_sleep = False

def _standby_due():
    """
    Whether to go dark.

    Never on a Pico that has not once heard from a PC: that is standalone use,
    where the coolant half works perfectly well on its own and blanking it
    would just look broken.
    """
    return (STANDBY_AFTER_MS > 0
            and pc_last_ms is not None
            and _idle_ms > STANDBY_AFTER_MS)


def enter_standby(manual=False):
    global _standby, _manual_sleep, _tear_what, _tear_level, _settle_ms, _row_banner_ms
    _tear_what = _tear_level = _settle_ms = _row_banner_ms = 0
    _standby = True
    _manual_sleep = manual
    # Backlight first: the panel may show anything on its way into sleep, and
    # there is no reason for that to be visible.
    if tft.backlight is not None:
        tft.backlight.value(0)
    tft.sleep_mode(True)


def leave_standby():
    global _standby, _manual_sleep, _idle_ms, _last_temp_key, _last_pc_key
    _standby = False
    _manual_sleep = False
    _idle_ms = 0
    tft.sleep_mode(False)
    time.sleep_ms(120)                # the ST7789 wants this after SLPOUT
    # Nothing was drawn while dark and the panel's contents are not worth
    # trusting, so rebuild the screen before lighting it.
    draw_static_screen()
    _last_temp_key = None             # force the cached panels to redraw
    _last_pc_key = None
    if tft.backlight is not None:
        tft.backlight.value(1)


def _cycle_zoom():
    """
    Step to the next window in ZOOM_LEVELS, wrapping back to the full one. The
    glitch that follows is what draws it - at once, not up to GRAPH_PERIOD_MS
    later, which is the point of a button for this.
    """
    global _zoom_level
    _zoom_level = (_zoom_level + 1) % len(ZOOM_LEVELS)


def _torn(part):
    """How badly `part`, one of the TEAR_ bits, is torn right now: 0 for not."""
    return _tear_level if _tear_what & part else 0


def _redraw(what):
    """Draw the parts in `what` again, as torn as they now are."""
    if _standby or not what:
        return
    if what & (TEAR_ROW | TEAR_HEADER) and draw_pc_panel():
        tft.blit_buffer(pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H)
    if what & TEAR_HEADER and draw_temperature(coolant_c):
        tft.blit_buffer(temp_buf, TEMP_BUF_SCREEN_X, TEMP_BUF_SCREEN_Y,
                        TEMP_BUF_W, TEMP_BUF_H)
    if what & TEAR_GRAPHS:
        _push_live()
        try:
            draw_temp_graph()
            draw_power_graph()
        finally:
            _pop_live()


def _set_tear(what, level):
    global _tear_what, _tear_level
    if _tear_what and what != _tear_what and _tear_level:
        old = _tear_what
        _tear_level = 0
        _redraw(old)                    # put the other part back as it was
    if what == _tear_what and level == _tear_level:
        return
    _tear_what, _tear_level = what, level
    _redraw(what)


def _settle(what, level=GLITCH_MAX):
    """Let `what` heal from `level`, over that share of GLITCH_MS."""
    global _settle_ms, _tear_level
    _settle_ms = GLITCH_MS * level // GLITCH_MAX
    _tear_level = -1                    # draw it again, whatever was there
    _set_tear(what, level)


def _row_after_press():
    """
    What the row button makes of the row, as `(rotating, mode)`: from
    rotating, to pinned on each mode in turn, and back to rotating. With
    rotation switched off it only steps and wraps.
    """
    if _row_auto:
        return False, 0
    if _row_mode + 1 < len(_ROW_DRAW) or ROW_ROTATE_MS <= 0:
        return False, (_row_mode + 1) % len(_ROW_DRAW)
    return True, _row_mode


def _cycle_row_mode():
    """
    The row button's job. Drawn by the glitch that follows, like the zoom.
    """
    global _row_mode, _row_auto
    _row_auto, _row_mode = _row_after_press()
    if _row_auto:
        _show_next_row(-1)


def _row_has_data(mode):
    """Whether `mode` has a number to show, rather than dashes."""
    if mode == ROW_PUMP:
        return pc_pump is not None
    if mode == ROW_FPS:
        return pc_fps is not None
    if mode == ROW_MOUSE:
        return pc_dpi is not None or pc_mouse_batt is not None
    return pc_frame_ms is not None


def _show_next_row(after):
    """
    Move the rotation on to the first mode past slot `after` with something
    to show - which is `after` itself again when it is the only one. With
    nothing to show anywhere, which is what no PC looks like, it rests on the
    first, dashes and all.
    """
    global _row_mode, _row_slot, _row_dwell_ms
    count = len(ROW_ROTATION)
    slot = 0
    if pc_link_fresh():
        for step in range(1, count + 1):
            candidate = (after + step) % count
            if _row_has_data(ROW_ROTATION[candidate]):
                slot = candidate
                break
    _row_slot = slot
    _row_mode = ROW_ROTATION[slot]
    _row_dwell_ms = 0


def _rotate_row(elapsed_ms):
    """
    One tick of the bottom row rotating by itself; nothing while it is pinned.

    A mode gets ROW_ROTATE_MS and then the next one with something to show
    does. One that loses its data mid-turn - the game was closed, the mouse
    went to sleep - gives way at once rather than sitting on dashes until its
    time is up. Passing those over is also what leaves a desktop with nothing
    rendering and nobody at the mouse showing the pump, exactly as it did
    before any of this.

    A stalled pump holds the row for as long as it lasts. It is the one
    failure on this display that matters, and an alarm that spends three
    quarters of its time rotated out of sight is not much of one.
    """
    global _row_mode, _row_dwell_ms
    if not _row_auto:
        return
    live = pc_link_fresh()
    if live and pc_pump is not None and pc_pump < PUMP_MIN_RPM:
        _row_mode = ROW_PUMP
        _row_dwell_ms = 0
        return
    _row_dwell_ms += elapsed_ms
    if (_row_dwell_ms >= ROW_ROTATE_MS
            or _row_mode != ROW_ROTATION[_row_slot]     # the pump has recovered
            or not (live and _row_has_data(_row_mode))):
        _show_next_row(_row_slot)


def _poll_standby():
    """
    Going dark when the PC has been gone long enough, and lighting back up
    when it returns.

    A panel put to sleep by its button is not woken by the PC: the PC was
    already talking when the panel went dark on purpose, so it "still talking"
    a moment later says nothing. That check is for the idle-timeout case,
    where the PC being fresh again means it was gone - silent for the whole
    `STANDBY_AFTER_MS` - and has only just come back.
    """
    if _standby:
        if not _manual_sleep and pc_link_fresh():
            leave_standby()
    elif _standby_due():
        enter_standby()


def _button_action(index):
    """
    Do a button's job, and glitch its result into place. Going back to
    rotating need not change what the row shows, so the row says ROTATING for
    a moment first.
    """
    global _row_banner_ms
    if index == BTN_ZOOM:
        _cycle_zoom()
        _settle(TEAR_GRAPHS)
    elif index == BTN_SLEEP:
        enter_standby(manual=True)
    else:
        _cycle_row_mode()
        if _row_auto:
            _row_banner_ms = ROTATING_MS
        _settle(TEAR_ROW)


def _poll_buttons():
    """
    One look at the buttons. Called every BUTTON_POLL_MS while the main loop
    waits out its tick, so a hold is timed far finer than the tick is.

    See the top of this section for the rules; this is them, in order: no
    button down, a button newly down, a button still down.
    """
    global _btn_held, _btn_held_ms, _btn_up_ms, _btn_spent
    global _btn_last_ms, _settle_ms

    now = time.ticks_ms()
    elapsed = 0 if _btn_last_ms is None else time.ticks_diff(now, _btn_last_ms)
    _btn_last_ms = now

    down = -1
    index = 0
    for key in _wake_keys:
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
        if not _btn_spent and _tear_level > 0:
            _settle(_tear_what, _tear_level)    # given up on: let it heal
        _btn_held = -1
        _btn_spent = False
        return

    if down != _btn_held:
        if not _btn_spent and _tear_level > 0:
            _settle(_tear_what, _tear_level)    # swapped for another mid-hold
        _btn_held = down
        _btn_held_ms = 0
        _btn_up_ms = 0
        _btn_spent = False
        return

    _btn_up_ms = 0
    if _btn_spent:
        return
    _btn_held_ms += elapsed

    if _standby:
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
        _settle_ms = 0
        _set_tear(_BUTTON_TEARS[down],
                  1 + _btn_held_ms * GLITCH_MAX // BUTTON_HOLD_MS)

# =========================================================
# STATIC SCREEN (drawn once directly to the display)
# =========================================================
def draw_static_screen():
    tft.fill(BG)
    tft.fill_rect(GRAPH_X - 4, G1_Y - 4, GRAPH_W + 8, G1_H + 8, PANEL)
    tft.fill_rect(GRAPH_X - 4, G2_Y - 4, GRAPH_W + 8, G2_H + 8, PANEL)
    tft.text(font_small, "COOLANT", LABEL_X, LABEL_Y, TEXT_DIM, BG)

# =========================================================
# HEADER: BIG COOLANT NUMBER
# =========================================================
_last_temp_key = None

def draw_temperature(temp):
    """Returns True if the buffer changed and needs blitting."""
    global _last_temp_key

    # Dashes around the decimal point, so they sit where the digits would.
    temp_text = "--.-" if temp is None else "{:4.1f}".format(temp)
    torn = _torn(TEAR_HEADER)
    key = (temp_text, torn)
    if key == _last_temp_key:
        return False
    _last_temp_key = key

    _buf_fill(temp_buf, BG)
    color = STALE if temp is None else temp_color(temp)

    _gtext(temp_buf, TEMP_BUF_W, TEMP_BUF_H, font_big, temp_text, 0, TEMP_INSET_Y,
           color, torn)

    deg_x = len(temp_text) * font_big.WIDTH + 4
    _gtext(temp_buf, TEMP_BUF_W, TEMP_BUF_H, font_med, "C", deg_x, 8, TEXT_DIM, torn)
    if torn:
        _tear(temp_buf, TEMP_BUF_W, 0, TEMP_BUF_H, torn)
    return True

# =========================================================
# HEADER: CPU / GPU / PUMP READOUT
# =========================================================
_last_pc_key = None

# Missing values are two dashes, right-aligned in their column so they land
# where the digits would. Filling the column instead ("----") crowds the label
# it sits next to, and a lone "-" strands itself against the panel edge.
NO_VALUE_3 = " --"
NO_VALUE_4 = "  --"
NO_VALUE_5 = "   --"


def _pc_row(label, y, label_color, value_text, value_color, value_unit=None,
            watt_text=None, watt_color=None,
            value_x=PC_COL_VALUE, unit_x=PC_COL_VALUE_UNIT):
    # The CPU and GPU labels carry the series colour - that is what identifies
    # the traces on the graphs below, so neither graph needs a legend.
    _mtext(font_med, label, 0, y, label_color)
    _mtext(font_med, value_text, value_x, y, value_color)
    if value_unit is not None:
        # The unit belongs to its value, so it is drawn in the same colour.
        _mtext(font_small, value_unit, unit_x, y + PC_UNIT_DY, value_color)
    if watt_text is not None:
        _mtext(font_med, watt_text, PC_COL_WATTS, y, watt_color)
        _mtext(font_small, "W", PC_COL_WATTS_UNIT, y + PC_UNIT_DY, watt_color)


def _int_or_none(value):
    return None if value is None else int(value)


def _draw_pump_row(y, live):
    rpm = _int_or_none(pc_pump) if live else None
    if rpm is None:
        _pc_row("PUMP", y, STALE, NO_VALUE_4, STALE, "RPM",
                value_x=PC_COL_PUMP, unit_x=PC_COL_PUMP_UNIT)
        return
    # A stalled pump is the one failure that actually matters here, so it
    # gets the alarm colour rather than blending in.
    _pc_row("PUMP", y, PUMP_COL, "{:4d}".format(rpm),
            CRIT if rpm < PUMP_MIN_RPM else TEXT_BRIGHT, "RPM",
            value_x=PC_COL_PUMP, unit_x=PC_COL_PUMP_UNIT)


def _draw_fps_row(y, live):
    """
    The frame rate, coloured and captioned by what is limiting it.

    The label on the left already says these are frames per second, so a "FPS"
    on the right was repeating itself. It says "CPU" or "GPU" instead, and the
    number takes that part's own colour along with it - the same colour its
    label and its trace carry everywhere else on the display. The number is
    what reads from across the room; the small caption is what says the colour
    is naming a part here, rather than a temperature running hot, which is
    what a warm number means on the rows above.

    With neither side saturated - which is what a frame cap or vsync looks
    like, and is not a bottleneck worth naming - the number stays plain and
    the caption falls back to "FPS".
    """
    fps = _int_or_none(pc_fps) if live else None
    if fps is None:
        _pc_row("FPS", y, STALE, NO_VALUE_4, STALE, "FPS",
                value_x=PC_COL_PUMP, unit_x=PC_COL_PUMP_UNIT)
        return
    if pc_bound == "C":
        unit, color = "CPU", CPU_COL
    elif pc_bound == "G":
        unit, color = "GPU", GPU_COL
    else:
        unit, color = "FPS", TEXT_BRIGHT
    _pc_row("FPS", y, FPS_COL, "{:4d}".format(fps), color, unit,
            value_x=PC_COL_PUMP, unit_x=PC_COL_PUMP_UNIT)


def _draw_frame_row(y, live):
    ms = pc_frame_ms if live else None
    _pc_row("FRAME", y, FPS_COL if ms is not None else STALE,
            NO_VALUE_5 if ms is None else "{:5.1f}".format(ms),
            STALE if ms is None else TEXT_BRIGHT, "ms",
            value_x=PC_COL_FRAME, unit_x=PC_COL_FRAME_UNIT)


def _thousands(value):
    """
    1600 -> "1.6K", 4000 -> "4K", 26000 -> "26K": a count the way it is said.

    Left as plain digits where the short form would not be the shorter one -
    1650 against "1.65K" - and under a thousand, where there is nothing to
    shorten.
    """
    digits = "{:d}".format(value)
    whole, rest = divmod(value, 1000)
    if whole == 0:
        return digits
    if rest == 0:
        short = "{:d}K".format(whole)
    elif rest % 100 == 0:
        short = "{:d}.{:d}K".format(whole, rest // 100)
    elif rest % 10 == 0:
        short = "{:d}.{:02d}K".format(whole, rest // 10)
    else:
        return digits
    return short if len(short) <= len(digits) else digits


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
_mouse_awake_ms = 0     # time the mouse has been answering, uncharged
_drain_last = None      # the level last seen, percent
_drain_from = None      # (level, _mouse_awake_ms) at the first drop since a charge
_drain_rate = None      # percent per awake hour


def _track_drain(elapsed_ms):
    """One tick of watching the battery go down. Called by the main loop."""
    global _mouse_awake_ms, _drain_last, _drain_from, _drain_rate
    if pc_mouse_batt is None or not pc_link_fresh():
        return
    level = int(pc_mouse_batt)
    if pc_mouse_chg:
        _drain_last, _drain_from = level, None
        return
    _mouse_awake_ms += elapsed_ms
    last = _drain_last
    if last is None or level > last + 1:
        # First sight of it, or charged somewhere this did not see.
        _drain_last, _drain_from = level, None
    elif level == last - 1:
        _drain_last = level
        if _drain_from is None:
            _drain_from = (level, _mouse_awake_ms)
        else:
            fallen = _drain_from[0] - level
            hours = (_mouse_awake_ms - _drain_from[1]) / 3_600_000
            if fallen >= DRAIN_MIN_DROP and hours > 0:
                _drain_rate = fallen / hours
    elif level < last - 1:
        # More than a tick at once: used where this could not count the time.
        # Measure again from here.
        _drain_last, _drain_from = level, (level, _mouse_awake_ms)
    # One up is the reading wobbling between two levels, not a charge.


def _mouse_left_min(live):
    """Minutes of use the battery has left, when that is worth showing."""
    if (not live or _drain_rate is None or pc_mouse_batt is None or pc_mouse_chg):
        return None
    left = int(pc_mouse_batt * 60 / _drain_rate)
    return left if left < MOUSE_LEFT_SHOW_MIN else None


# The mouse row's two faces take turns while there is a time left to show:
# the settings and level for MOUSE_INFO_MS, the time left for MOUSE_LEFT_MS,
# glitching from one to the other.
_mouse_ms = 0           # how long the row has been taking turns
_anim_last_ms = None    # ticks at the last _animate, to measure the next by
# How corrupted the pc panel row being drawn is, 0 to GLITCH_MAX - set around
# each row by draw_pc_panel, and read by _mtext underneath it.
_glitch = 0
_GLITCH_COLS = (TEXT_BRIGHT, MOUSE_COL, CRIT, PUMP_COL)


def _glitch_frame(old, new, t):
    step = t * GLITCH_STEPS // GLITCH_MS
    half = GLITCH_STEPS // 2
    if step < half:
        return old, step + 1                # coming apart
    return new, GLITCH_STEPS - step         # and back together as the other


def _mouse_face():
    """(face, glitch): face 0 is the settings and level, 1 the time left."""
    t = _mouse_ms % (MOUSE_INFO_MS + MOUSE_LEFT_MS + 2 * GLITCH_MS)
    if t < MOUSE_INFO_MS:
        return 0, 0
    t -= MOUSE_INFO_MS
    if t < GLITCH_MS:
        return _glitch_frame(0, 1, t)
    t -= GLITCH_MS
    if t < MOUSE_LEFT_MS:
        return 1, 0
    return _glitch_frame(1, 0, t - MOUSE_LEFT_MS)


def _animate():
    """
    Everything that moves faster than a tick: a tear healing, ROTATING giving
    the row back, and the mouse row's turns. Called between the buttons'
    looks.
    """
    global _mouse_ms, _anim_last_ms, _settle_ms, _row_banner_ms
    now = time.ticks_ms()
    elapsed = 0 if _anim_last_ms is None else time.ticks_diff(now, _anim_last_ms)
    _anim_last_ms = now
    if _row_banner_ms > 0:
        _row_banner_ms -= elapsed
        if _row_banner_ms <= 0:
            _settle(TEAR_ROW)           # and into whatever the rotation shows
    if _settle_ms > 0:
        _settle_ms -= elapsed
        _set_tear(_tear_what, 0 if _settle_ms <= 0
                  else 1 + (_settle_ms - 1) * GLITCH_MAX // GLITCH_MS)
    if _row_mode != ROW_MOUSE or _mouse_left_min(pc_link_fresh()) is None:
        _mouse_ms = 0
        return
    _mouse_ms += elapsed
    if not _standby and draw_pc_panel():
        tft.blit_buffer(pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H)


def _gtext(buf, bw, bh, font, text, x, y, color, amount):
    """
    _buf_text, corrupted as far as `amount` (0 to GLITCH_MAX) says: that share
    of the characters swapped for others, in the wrong colour and a pixel or
    two off the line.
    """
    if not amount:
        _buf_text(buf, font, text, x, y, color, BG, bw, bh)
        return
    odds = amount * 48                      # out of 256: up to three in four
    for ch in text:
        if ch != " " and random.getrandbits(8) < odds:
            _buf_text(buf, font, chr(33 + random.getrandbits(6)), x,
                      y + random.getrandbits(2) - 1,
                      _GLITCH_COLS[random.getrandbits(2)], BG, bw, bh)
        else:
            _buf_text(buf, font, ch, x, y, color, BG, bw, bh)
        x += font.WIDTH


def _mtext(font, text, x, y, color):
    """_gtext into the pc panel, as corrupted as the row being drawn is."""
    _gtext(pc_buf, PC_BUF_W, PC_BUF_H, font, text, x, y, color, _glitch)


def _tear(buf, bw, y, h, amount):
    """
    Shift bands of rows y to y + h sideways, wrapping round: more of them,
    and further, the larger `amount` is.
    """
    stride = bw * 2
    for _ in range(amount * (1 + h // 20)):
        top = y + random.getrandbits(8) % h
        shift = (2 + random.getrandbits(3) * amount) * 2
        if random.getrandbits(1):
            shift = stride - shift
        for row in range(top, min(top + 1 + random.getrandbits(2) * (1 + h // 32), y + h)):
            at = row * stride
            line = buf[at:at + stride]
            buf[at:at + stride] = line[shift:] + line[:shift]


def _draw_mouse_info(y, live):
    """
    The mouse: its DPI, its polling rate and its battery level, all at full
    size, each with its own unit - and no label on the row.

    A label could only name one of the three. Called "DPI", the row left the
    battery level under the wrong heading; "MOUSE" names them all and leaves
    room for none of them at a size that reads on the panel. So this one goes
    without: the units say which number is which, and the two settings' units
    are in the row's own colour, where a label's would have been.

    The DPI runs from the left edge and the level sits in the column the rows
    above spend on watts. The polling rate goes in what is left between them.
    Both settings are written in thousands - "1.6K", "4K" - because that is
    how they are said, and because the rate would not fit otherwise. On the
    rare day it still does not, it gives up its unit, and then its place.

    The level is the one that changes colour: green while it charges, warm
    when it is getting low and red when the mouse is about to stop.
    """
    dpi = _int_or_none(pc_dpi) if live else None
    batt = _int_or_none(pc_mouse_batt) if live else None
    rate = _int_or_none(pc_mouse_hz) if live else None
    if batt is None:
        batt_color = STALE
    elif pc_mouse_chg:
        batt_color = NORMAL
    elif batt <= MOUSE_BATT_CRIT:
        batt_color = CRIT
    elif batt <= MOUSE_BATT_LOW:
        batt_color = HOT
    else:
        batt_color = TEXT_BRIGHT

    dpi_text = NO_VALUE_4 if dpi is None else _thousands(dpi)
    left = len(dpi_text) * font_med.WIDTH + 2
    _mtext(font_med, dpi_text, 0, y, STALE if dpi is None else TEXT_BRIGHT)
    _mtext(font_small, "DPI", left, y + PC_UNIT_DY, STALE if dpi is None else MOUSE_COL)
    left += 3 * font_small.WIDTH

    batt_text = NO_VALUE_3 if batt is None else "{:3d}".format(batt)
    _mtext(font_med, batt_text, PC_COL_WATTS, y, batt_color)
    _mtext(font_small, "%", PC_COL_WATTS_UNIT, y + PC_UNIT_DY, batt_color)
    # Where the level's first character actually is: the field is three wide
    # and right-aligned, so usually a character further in than its column.
    right = PC_COL_WATTS + (3 - len(batt_text.strip())) * font_med.WIDTH

    if rate is None:
        return
    rate_text = _thousands(rate)
    digits_w = len(rate_text) * font_med.WIDTH
    unit_w = 1 + 2 * font_small.WIDTH
    room = right - left - 4             # 2px of air either side, at least
    if digits_w > room:
        return
    if digits_w + unit_w > room:
        unit_w = 0
    x = left + (right - left - digits_w - unit_w) // 2
    _mtext(font_med, rate_text, x, y, TEXT_BRIGHT)
    if unit_w:
        _mtext(font_small, "HZ", x + digits_w + 1, y + PC_UNIT_DY, MOUSE_COL)


def _draw_mouse_left(y, minutes):
    """The battery's time left: "CHARGE IN 4.2H", and "45M" under the hour."""
    if minutes >= 600:
        value = "{:d}H".format(minutes // 60)
    elif minutes >= 60:
        value = "{:.1f}H".format(minutes / 60)
    else:
        value = "{:d}M".format(minutes)
    color = CRIT if minutes < MOUSE_LEFT_CRIT_MIN else HOT
    _mtext(font_med, "CHARGE", 0, y, MOUSE_COL)
    _mtext(font_small, "IN", 6 * font_med.WIDTH + 2, y + PC_UNIT_DY, MOUSE_COL)
    _mtext(font_med, value, PC_BUF_W - len(value) * font_med.WIDTH, y, color)


def _draw_mouse_row(y, live):
    global _glitch
    minutes = _mouse_left_min(live)
    face, glitch = (0, 0) if minutes is None else _mouse_face()
    if glitch > _glitch:
        _glitch = glitch
    if face:
        _draw_mouse_left(y, minutes)
    else:
        _draw_mouse_info(y, live)


def _draw_banner(y, live):
    """ROTATING across the row, while the button hands it back."""
    text = "ROTATING"
    _mtext(font_med, text, (PC_BUF_W - len(text) * font_med.WIDTH) // 2, y, TEXT_BRIGHT)


_ROW_DRAW = (_draw_pump_row, _draw_fps_row, _draw_frame_row, _draw_mouse_row)


def draw_pc_panel():
    """Returns True if the buffer changed and needs blitting."""
    global _last_pc_key, _glitch

    live = pc_link_fresh()
    # Only what the current mode actually shows goes in the key. A frame rate
    # moving while the row is on the pump is not a reason to redraw, and at
    # 250ms a tick that would otherwise be most of them.
    if _row_banner_ms > 0:
        bottom = None
    elif _row_mode == ROW_PUMP:
        bottom = (_int_or_none(pc_pump),)
    elif _row_mode == ROW_FPS:
        bottom = (_int_or_none(pc_fps), pc_bound)
    elif _row_mode == ROW_FRAME:
        bottom = (None if pc_frame_ms is None else round(pc_frame_ms, 1),)
    else:
        minutes = _mouse_left_min(live)
        bottom = (_int_or_none(pc_dpi), _int_or_none(pc_mouse_batt), pc_mouse_chg,
                  _int_or_none(pc_mouse_hz), minutes,
                  None if minutes is None else _mouse_face())

    key = (live, _row_mode,
           None if pc_cpu is None else int(pc_cpu),
           None if pc_gpu is None else int(pc_gpu),
           None if pc_cpu_w is None else int(pc_cpu_w),
           None if pc_gpu_w is None else int(pc_gpu_w),
           bottom, _torn(TEAR_ROW), _torn(TEAR_HEADER))
    if key == _last_pc_key:
        return False
    _last_pc_key = key

    _buf_fill(pc_buf, BG)

    _glitch = _torn(TEAR_HEADER)
    for label, color, temp, watts, y in (
            ("CPU", CPU_COL, pc_cpu, pc_cpu_w, PC_ROW_Y[0]),
            ("GPU", GPU_COL, pc_gpu, pc_gpu_w, PC_ROW_Y[1])):
        if live and temp is not None:
            _pc_row(label, y, color, "{:4.0f}".format(temp), pc_temp_color(temp),
                    "C",
                    "{:3.0f}".format(watts) if watts is not None else NO_VALUE_3,
                    TEXT_BRIGHT if watts is not None else STALE)
        else:
            _pc_row(label, y, STALE, NO_VALUE_4, STALE, "C", NO_VALUE_3, STALE)
        if _glitch:
            _tear(pc_buf, PC_BUF_W, y, 16, _glitch)

    y = PC_ROW_Y[2]
    _glitch = _torn(TEAR_ROW)
    (_draw_banner if _row_banner_ms > 0 else _ROW_DRAW[_row_mode])(y, live)
    if _glitch:
        _tear(pc_buf, PC_BUF_W, y, 16, _glitch)
    _glitch = 0
    return True

# =========================================================
# GRAPH ENGINE
#
# The newest point sits on the right edge and history extends leftwards, so
# "now" is always in the same place regardless of window or zoom level.
# =========================================================
X_STEP  = (GRAPH_W - 1) / (HISTORY_POINTS - 1)             # full window; also the default below
X_STEPS = tuple((GRAPH_W - 1) / (p - 1) for p in ZOOM_POINTS)   # one per zoom level


def _graph_background(buf, bw, bh, nbytes, hlines=True):
    _buf_fill(buf, PANEL, nbytes)
    if hlines:
        for i in range(1, 4):                   # horizontal grid
            _buf_hline(buf, 0, (bh * i) // 4, bw, GRID, bw, bh)
    for i in range(1, 6):                       # six even divisions of the window
        _buf_vrun(buf, (bw - 1) * i // 6, 0, bh - 1, GRID, bw, bh)


def _series_range(series_list, min_span=2.0):
    """Common (tmin, span) across every series that has data."""
    lo = None
    hi = None
    for data in series_list:
        for v in data:
            if v != v:            # NaN marks a missing bucket
                continue
            if lo is None or v < lo:
                lo = v
            if hi is None or v > hi:
                hi = v
    if lo is None:
        return None, None
    span = max(min_span, hi - lo)
    mid = (lo + hi) / 2
    return mid - span / 2, span


def _latest(data):
    """Newest real (non-NaN) sample, for colouring things by its value."""
    for i in range(len(data) - 1, -1, -1):
        v = data[i]
        if v == v:              # not NaN - a real reading
            return v
    return None


# One column's y and colour, filled in by _plot_series and drawn by _plot_run.
_PLOT_GAP = 0xFFFF          # no data for this column; break the line
_PLOT_YS = array('H', bytearray(GRAPH_W * 2))
_PLOT_COLS = array('H', bytearray(GRAPH_W * 2))
_PLOT_META = array('i', bytearray(7 * 4))  # bw, bh, start_px, count, half_width, bg1, bg2


@micropython.viper
def _plot_run(buf: ptr16, ys: ptr16, cols: ptr16, meta: ptr32):
    """
    Draw a whole prepared series - one call rather than one per column, since
    the joining-up and the pixels are all integer work.
    """
    buf_w = int(meta[0])
    buf_h = int(meta[1])
    start = int(meta[2])
    count = int(meta[3])
    half = int(meta[4])

    prev = -1                       # y of the column before, -1 after a gap
    i = 0
    while i < count:
        py = int(ys[i])
        if py == 0xFFFF:
            prev = -1
        else:
            top = py - half
            bot = py + half
            if prev >= 0:           # span the step, so the line joins up
                if prev - half < top:
                    top = prev - half
                if prev + half > bot:
                    bot = prev + half
            if top < 0:
                top = 0
            if bot > buf_h - 1:
                bot = buf_h - 1
            color = int(cols[i])
            value = ((color & 0xFF) << 8) | ((color >> 8) & 0xFF)
            index = top * buf_w + start + i
            n = bot - top + 1
            while n > 0:
                buf[index] = value
                index = index + buf_w
                n = n - 1
            prev = py
        i = i + 1


@micropython.viper
def _plot_run_blend(buf: ptr16, ys: ptr16, cols: ptr16, meta: ptr32):
    """
    Same joined-line draw as `_plot_run`, for a series drawn on top of others
    that share its pixel rows - two independent scales share the same panel
    height, so a column can belong to more than one trace.

    A pixel that already holds plain panel background (`meta[5]`) or grid
    (`meta[6]`) draws solid, exactly as `_plot_run` would. Anything else is
    something another trace already put there. Rather than replace it
    outright, or split the colour evenly with it, the pixel is weighted 3:1
    toward this line - a single crossing still visibly blends into the
    other trace, but a run of columns where the two exactly coincide (a
    flat silicon reading under a flat coolant one, say) keeps reading as
    this line's own colour instead of settling into a flat, third colour
    that belongs to neither and reads as this line having stopped.
    """
    buf_w = int(meta[0])
    buf_h = int(meta[1])
    start = int(meta[2])
    count = int(meta[3])
    half = int(meta[4])
    # Stored pixels are byte-swapped (see `_fill16`); swap the two background
    # colours once here rather than un-swapping every pixel read below.
    bg1 = int(meta[5])
    bg1 = ((bg1 & 0xFF) << 8) | ((bg1 >> 8) & 0xFF)
    bg2 = int(meta[6])
    bg2 = ((bg2 & 0xFF) << 8) | ((bg2 >> 8) & 0xFF)

    prev = -1
    i = 0
    while i < count:
        py = int(ys[i])
        if py == 0xFFFF:
            prev = -1
        else:
            top = py - half
            bot = py + half
            if prev >= 0:
                if prev - half < top:
                    top = prev - half
                if prev + half > bot:
                    bot = prev + half
            if top < 0:
                top = 0
            if bot > buf_h - 1:
                bot = buf_h - 1
            color = int(cols[i])
            value = ((color & 0xFF) << 8) | ((color >> 8) & 0xFF)
            fr = (color >> 11) & 0x1F
            fg = (color >> 5) & 0x3F
            fb = color & 0x1F
            index = top * buf_w + start + i
            n = bot - top + 1
            while n > 0:
                existing = int(buf[index])
                if existing == bg1 or existing == bg2:
                    buf[index] = value
                else:
                    # 3:1 toward this line's colour - see the docstring for
                    # why an even split does not stay legible.
                    ex = ((existing & 0xFF) << 8) | ((existing >> 8) & 0xFF)
                    er = (ex >> 11) & 0x1F
                    eg = (ex >> 5) & 0x3F
                    eb = ex & 0x1F
                    nr = (fr * 3 + er) >> 2
                    ng = (fg * 3 + eg) >> 2
                    nb = (fb * 3 + eb) >> 2
                    blended = (nr << 11) | (ng << 5) | nb
                    buf[index] = ((blended & 0xFF) << 8) | ((blended >> 8) & 0xFF)
                index = index + buf_w
                n = n - 1
            prev = py
        i = i + 1


def _plot_series(buf, bw, bh, data, color, tmin, span, half_width=1, blend_bg=None,
                 x_step=X_STEP):
    """
    `color` is either a 565 value or a function of the sample value.

    `blend_bg` is `(panel_color, grid_color)` for a series drawn where
    another one may already be - see `_plot_run_blend`. `None` (the default)
    draws solid, as every series but the coolant one does.

    `x_step` is pixels per bucket for the window currently on screen - the
    full window by default, or one of `X_STEPS` when a caller wants a
    shorter trailing slice of history spread across the full graph width
    instead of bunched at the right edge.
    """
    tinted = callable(color)
    n = len(data)
    if n < 1:
        return

    x_first = (bw - 1) - (n - 1) * x_step       # x of data[0]
    start_px = int(x_first) if x_first > 0 else 0
    inv_span = 1.0 / span
    usable = bh - 1

    # Interpolation is floating point, which viper does not do, so the values
    # are worked out here and the drawing handed over in one go.
    ys = _PLOT_YS
    cols = _PLOT_COLS
    count = 0

    for px in range(start_px, bw):
        pos = (px - x_first) / x_step
        if pos < 0:
            pos = 0.0
        i = int(pos)
        if i >= n - 1:
            val = data[n - 1]
            if val != val:                # NaN marks a missing bucket
                val = None
        else:
            a = data[i]
            b = data[i + 1]
            if a != a or b != b:          # NaN marks a missing bucket
                val = None
            else:
                val = a + (b - a) * (pos - i)

        if val is None:                          # gap in the data
            ys[count] = _PLOT_GAP
        else:
            f = (val - tmin) * inv_span
            if f < 0.04:
                f = 0.04
            elif f > 0.96:
                f = 0.96
            ys[count] = usable - int(f * usable)
            cols[count] = color(val) if tinted else color
        count += 1

    meta = _PLOT_META
    meta[0] = bw
    meta[1] = bh
    meta[2] = start_px
    meta[3] = count
    meta[4] = half_width
    if blend_bg is None:
        _plot_run(buf, ys, cols, meta)
    else:
        meta[5], meta[6] = blend_bg
        _plot_run_blend(buf, ys, cols, meta)


def _scale_labels(buf, bw, bh, tmin, span, unit, color=TEXT_DIM, right=False):
    """
    High and low value of a scale, at the top and bottom edge respectively.

    The label doubles as the scale's axis this way: the number at a given
    edge is what the trace touching that edge means, with no separate
    lookup between a number and the height it describes.
    """
    hi_text = "{:.0f}{}".format(tmin + span, unit)
    lo_text = "{:.0f}{}".format(tmin, unit)
    hi_x = (bw - 2 - len(hi_text) * font_small.WIDTH) if right else 2
    lo_x = (bw - 2 - len(lo_text) * font_small.WIDTH) if right else 2
    _buf_text_halo(buf, font_small, hi_text, hi_x, 1, color, PANEL, bw, bh)
    _buf_text_halo(buf, font_small, lo_text, lo_x, bh - font_small.HEIGHT - 1,
                   color, PANEL, bw, bh)


def _graph_window():
    """(point count, x-step, series to read) for the window on screen."""
    series = ALL_FINE_SERIES if ZOOM_FINE[_zoom_level] else ALL_SERIES
    return ZOOM_POINTS[_zoom_level], X_STEPS[_zoom_level], series


def draw_temp_graph():
    """
    Coolant, CPU and GPU on one panel, on two scales.

    Coolant moves across a couple of degrees while the silicon moves across
    tens, so a single shared range would squash the coolant trace into a line
    a few pixels tall - the one series you most want to read. Instead the
    silicon is labelled down the left and coolant down the right in its own
    colour, and each uses the full panel height. The time axis is shared, so
    load and its effect on the water line up vertically.

    Three traces on one panel gets busy, so everything except coolant is
    turned down: the silicon is hairline and muted, and the horizontal grid is
    dropped - with two scales in play those lines corresponded to neither, so
    they were decoration that happened to look like information.

    Coolant is the same weight as the other two rather than a thicker line,
    so where it crosses a silicon trace it blends into it instead of
    erasing it - a thin line keeps that overlap short to begin with.
    """
    bw, bh = GRAPH_W, G1_H
    _graph_background(graph_buf, bw, bh, _G1_BYTES, hlines=False)

    points, step, series = _graph_window()
    loop_series, cpu_series, gpu_series = series[0], series[1], series[2]
    cpu_view = cpu_series.hist[-points:]
    gpu_view = gpu_series.hist[-points:]
    loop_view = loop_series.hist[-points:]

    si_min, si_span = _series_range((cpu_view, gpu_view))
    lo_min, lo_span = _series_range((loop_view,))

    # Silicon first, so coolant lands on top of it where they cross.
    if si_min is not None:
        _plot_series(graph_buf, bw, bh, gpu_view, GPU_MUTED,
                     si_min, si_span, half_width=0, x_step=step)
        _plot_series(graph_buf, bw, bh, cpu_view, CPU_MUTED,
                     si_min, si_span, half_width=0, x_step=step)
    if lo_min is not None:
        _plot_series(graph_buf, bw, bh, loop_view, temp_color,
                     lo_min, lo_span, half_width=0, blend_bg=(PANEL, GRID),
                     x_step=step)

    # Labels last, after every trace - drawing order is what keeps the
    # halo legible, since a line plotted on top of it would poke straight
    # through the gaps between strokes.
    if si_min is not None:
        _scale_labels(graph_buf, bw, bh, si_min, si_span, "C")
    if lo_min is not None:
        newest = _latest(loop_view)
        _scale_labels(graph_buf, bw, bh, lo_min, lo_span, "C",
                     temp_color(newest) if newest is not None else NORMAL,
                     right=True)
    torn = _torn(TEAR_GRAPHS)
    if torn:
        _tear(graph_buf, bw, 0, bh, torn)
    tft.blit_buffer(memoryview(graph_buf)[:_G1_BYTES], GRAPH_X, G1_Y, bw, bh)


def draw_power_graph():
    """CPU and GPU power on a shared scale - both are watts, so they compare."""
    bw, bh = GRAPH_W, G2_H
    _graph_background(graph_buf, bw, bh, _G2_BYTES)

    points, step, series = _graph_window()
    cpu_w_series, gpu_w_series = series[3], series[4]
    cpu_w_view = cpu_w_series.hist[-points:]
    gpu_w_view = gpu_w_series.hist[-points:]

    # A 20 W floor stops idle jitter being amplified to fill the panel.
    pmin, pspan = _series_range((cpu_w_view, gpu_w_view), min_span=20.0)
    if pmin is not None:
        # Same weight and muted colours as the panel above: CPU is CPU on both,
        # and hairlines carry a spiky series like power better than thick ones.
        _plot_series(graph_buf, bw, bh, gpu_w_view, GPU_MUTED,
                     pmin, pspan, half_width=0, x_step=step)
        _plot_series(graph_buf, bw, bh, cpu_w_view, CPU_MUTED,
                     pmin, pspan, half_width=0, x_step=step)
        _scale_labels(graph_buf, bw, bh, pmin, pspan, "W")

    # Which window is on screen is otherwise only visible as a jump in
    # scale and how spread out the traces are - easy to not notice, and
    # then forget the graphs are zoomed in at all.
    window_text = ZOOM_LABELS[_zoom_level]
    window_x = bw - 2 - len(window_text) * font_small.WIDTH
    _buf_text_halo(graph_buf, font_small, window_text, window_x, 1,
                   TEXT_DIM, PANEL, bw, bh)
    torn = _torn(TEAR_GRAPHS)
    if torn:
        _tear(graph_buf, bw, 0, bh, torn)
    tft.blit_buffer(memoryview(graph_buf)[:_G2_BYTES], GRAPH_X, G2_Y, bw, bh)

# =========================================================
# HISTORY BOOKKEEPING
# =========================================================
def accumulate(loop_temp):
    loop_s.add(loop_temp)
    loop_fine.add(loop_temp)
    # Only fold PC values in while the link is alive, so a dead bridge leaves
    # a gap in the history rather than a flat line at the last known value.
    if pc_link_fresh():
        cpu_s.add(pc_cpu)
        gpu_s.add(pc_gpu)
        cpu_w_s.add(pc_cpu_w)
        gpu_w_s.add(pc_gpu_w)
        cpu_fine.add(pc_cpu)
        gpu_fine.add(pc_gpu)
        cpu_w_fine.add(pc_cpu_w)
        gpu_w_fine.add(pc_gpu_w)


def close_bucket():
    for series in ALL_SERIES:
        series.close()


def close_fine_bucket():
    for series in ALL_FINE_SERIES:
        series.close()


def _push_live():
    for series in ALL_SERIES:
        series.push_live()
    for series in ALL_FINE_SERIES:
        series.push_live()


def _pop_live():
    for series in ALL_SERIES:
        series.pop_live()
    for series in ALL_FINE_SERIES:
        series.pop_live()


# =========================================================
# MAIN
# =========================================================
def main():
    global _idle_ms, coolant_c

    draw_static_screen()

    shown = None

    now = time.ticks_ms()
    last_tick = now
    next_bucket_ms = time.ticks_add(now, BUCKET_MS)
    next_fine_bucket_ms = time.ticks_add(now, FINE_BUCKET_MS)
    next_graph_ms = now

    while True:
        poll_pc_link()

        now = time.ticks_ms()
        # Between two turns of this loop, so always a small number - unlike a
        # difference against whenever the PC last spoke, which may be days.
        elapsed = time.ticks_diff(now, last_tick)
        _idle_ms += elapsed
        last_tick = now

        _poll_standby()
        _rotate_row(elapsed)
        _track_drain(elapsed)

        # None is a thermistor that is not there. Nothing is carried over from
        # before it went: a number left on the display, or handed to the PC,
        # would be a frozen one, which a fan curve cannot tell from a steady
        # one. The PC series are still fed, so their graphs do not stop too.
        temp = read_temperature()
        if temp is None:
            shown = None
        else:
            shown = temp if shown is None else shown + EMA_ALPHA * (temp - shown)
        coolant_c = shown
        accumulate(temp)

        if not _standby and draw_temperature(shown):
            tft.blit_buffer(temp_buf, TEMP_BUF_SCREEN_X, TEMP_BUF_SCREEN_Y,
                            TEMP_BUF_W, TEMP_BUF_H)

        if not _standby and draw_pc_panel():
            tft.blit_buffer(pc_buf, PC_X, PC_Y, PC_BUF_W, PC_BUF_H)

        now = time.ticks_ms()
        if time.ticks_diff(now, next_bucket_ms) >= 0:
            close_bucket()
            next_bucket_ms = time.ticks_add(next_bucket_ms, BUCKET_MS)
            if time.ticks_diff(now, next_bucket_ms) >= 0:   # fell behind
                next_bucket_ms = time.ticks_add(now, BUCKET_MS)

        if time.ticks_diff(now, next_fine_bucket_ms) >= 0:
            close_fine_bucket()
            next_fine_bucket_ms = time.ticks_add(next_fine_bucket_ms, FINE_BUCKET_MS)
            if time.ticks_diff(now, next_fine_bucket_ms) >= 0:   # fell behind
                next_fine_bucket_ms = time.ticks_add(now, FINE_BUCKET_MS)
        # The timer is advanced even while dark, so it cannot fall so far
        # behind that ticks_diff stops meaning anything.
        if time.ticks_diff(now, next_graph_ms) >= 0:
            if not _standby:
                _push_live()
                try:
                    draw_temp_graph()
                    draw_power_graph()
                finally:
                    _pop_live()
            next_graph_ms = time.ticks_add(time.ticks_ms(), GRAPH_PERIOD_MS)

        # The tick's wait, in slices, with the buttons looked at between them:
        # a hold is timed, and its bar drawn, a good deal finer than a tick.
        waited = 0
        while waited < _TICK_MS:
            time.sleep_ms(BUTTON_POLL_MS)
            waited += BUTTON_POLL_MS
            _poll_buttons()
            _animate()


# Imported by firmware/main.py on the device, which then calls main(), and by
# tools/render_preview.py on the desktop, which must not fall into the loop.
# Running the file directly still runs the display.
if __name__ == "__main__":
    main()
