# =========================================================
# GRAPH ENGINE
#
# The newest point sits on the right edge and history extends leftwards, so
# "now" is always in the same place regardless of window or zoom level.
# =========================================================
import micropython
from array import array

import tear
from config import HISTORY_POINTS, ZOOM_POINTS, ZOOM_LABELS, ZOOM_FINE
from gfx import buf_fill, buf_hline, buf_vrun, buf_text_halo, tear_rows, temp_color
from history import ALL_SERIES, ALL_FINE_SERIES
from screen import (tft, graph_buf, font_small, PANEL, GRID, TEXT_DIM, NORMAL,
                    CPU_MUTED, GPU_MUTED, GRAPH_X, GRAPH_W, G1_Y, G1_H, G2_Y, G2_H,
                    G1_BYTES, G2_BYTES)
from tear import TEAR_GRAPHS

zoom_level = 0   # index into ZOOM_LEVELS/ZOOM_POINTS/ZOOM_LABELS; 0 = full window

X_STEP  = (GRAPH_W - 1) / (HISTORY_POINTS - 1)             # full window; also the default below
X_STEPS = tuple((GRAPH_W - 1) / (p - 1) for p in ZOOM_POINTS)   # one per zoom level


def _graph_background(buf, bw, bh, nbytes, hlines=True):
    buf_fill(buf, PANEL, nbytes)
    if hlines:
        for i in range(1, 4):                   # horizontal grid
            buf_hline(buf, 0, (bh * i) // 4, bw, GRID, bw, bh)
    for i in range(1, 6):                       # six even divisions of the window
        buf_vrun(buf, (bw - 1) * i // 6, 0, bh - 1, GRID, bw, bh)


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
    # Stored pixels are byte-swapped (see `_fill16` in gfx.py); swap the two background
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
    buf_text_halo(buf, font_small, hi_text, hi_x, 1, color, PANEL, bw, bh)
    buf_text_halo(buf, font_small, lo_text, lo_x, bh - font_small.HEIGHT - 1,
                   color, PANEL, bw, bh)


def _graph_window():
    """(point count, x-step, series to read) for the window on screen."""
    series = ALL_FINE_SERIES if ZOOM_FINE[zoom_level] else ALL_SERIES
    return ZOOM_POINTS[zoom_level], X_STEPS[zoom_level], series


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
    _graph_background(graph_buf, bw, bh, G1_BYTES, hlines=False)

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
    torn = tear.torn(TEAR_GRAPHS)
    if torn:
        tear_rows(graph_buf, bw, 0, bh, torn)
    tft.blit_buffer(memoryview(graph_buf)[:G1_BYTES], GRAPH_X, G1_Y, bw, bh)


def draw_power_graph():
    """CPU and GPU power on a shared scale - both are watts, so they compare."""
    bw, bh = GRAPH_W, G2_H
    _graph_background(graph_buf, bw, bh, G2_BYTES)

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
    window_text = ZOOM_LABELS[zoom_level]
    window_x = bw - 2 - len(window_text) * font_small.WIDTH
    buf_text_halo(graph_buf, font_small, window_text, window_x, 1,
                   TEXT_DIM, PANEL, bw, bh)
    torn = tear.torn(TEAR_GRAPHS)
    if torn:
        tear_rows(graph_buf, bw, 0, bh, torn)
    tft.blit_buffer(memoryview(graph_buf)[:G2_BYTES], GRAPH_X, G2_Y, bw, bh)
