# =========================================================
# THE HEADER
#
# Everything above the graphs: the static frame, the big coolant number and
# the CPU / GPU / bottom-row panel beside it.
# =========================================================
import link
import mouse
import rows
import tear
from config import PUMP_MIN_RPM, MOUSE_BATT_LOW, MOUSE_BATT_CRIT, MOUSE_LEFT_CRIT_MIN
from gfx import buf_fill, gtext, tear_rows, temp_color, pc_temp_color
from rows import ROW_PUMP, ROW_FPS, ROW_FRAME
from screen import (tft, temp_buf, pc_buf, font_small, font_med, font_big,
                    BG, PANEL, TEXT_DIM, TEXT_BRIGHT, PUMP_COL, NORMAL, HOT, CRIT,
                    CPU_COL, GPU_COL, FPS_COL, MOUSE_COL, STALE,
                    TEMP_BUF_W, TEMP_BUF_H, TEMP_INSET_Y, LABEL_X, LABEL_Y,
                    PC_BUF_W, PC_BUF_H, PC_COL_VALUE, PC_COL_VALUE_UNIT,
                    PC_COL_WATTS, PC_COL_WATTS_UNIT, PC_COL_PUMP, PC_COL_PUMP_UNIT,
                    PC_UNIT_DY, PC_ROW_Y, PC_COL_FRAME, PC_COL_FRAME_UNIT,
                    GRAPH_X, GRAPH_W, G1_Y, G1_H, G2_Y, G2_H)
from tear import TEAR_ROW, TEAR_HEADER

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
last_temp_key = None

def draw_temperature(temp):
    """Returns True if the buffer changed and needs blitting."""
    global last_temp_key

    # Dashes around the decimal point, so they sit where the digits would.
    temp_text = "--.-" if temp is None else "{:4.1f}".format(temp)
    torn = tear.torn(TEAR_HEADER)
    key = (temp_text, torn)
    if key == last_temp_key:
        return False
    last_temp_key = key

    buf_fill(temp_buf, BG)
    color = STALE if temp is None else temp_color(temp)

    gtext(temp_buf, TEMP_BUF_W, TEMP_BUF_H, font_big, temp_text, 0, TEMP_INSET_Y,
          color, torn)

    deg_x = len(temp_text) * font_big.WIDTH + 4
    gtext(temp_buf, TEMP_BUF_W, TEMP_BUF_H, font_med, "C", deg_x, 8, TEXT_DIM, torn)
    if torn:
        tear_rows(temp_buf, TEMP_BUF_W, 0, TEMP_BUF_H, torn)
    return True

# =========================================================
# HEADER: CPU / GPU / PUMP READOUT
# =========================================================
last_pc_key = None

# Missing values are two dashes, right-aligned in their column so they land
# where the digits would. Filling the column instead ("----") crowds the label
# it sits next to, and a lone "-" strands itself against the panel edge.
NO_VALUE_3 = " --"
NO_VALUE_4 = "  --"
NO_VALUE_5 = "   --"

# How corrupted the pc panel row being drawn is, 0 to GLITCH_MAX - set around
# each row by draw_pc_panel, and read by _mtext underneath it.
_glitch = 0


def _mtext(font, text, x, y, color):
    """gtext into the pc panel, as corrupted as the row being drawn is."""
    gtext(pc_buf, PC_BUF_W, PC_BUF_H, font, text, x, y, color, _glitch)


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
    rpm = _int_or_none(link.pc_pump) if live else None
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
    fps = _int_or_none(link.pc_fps) if live else None
    if fps is None:
        _pc_row("FPS", y, STALE, NO_VALUE_4, STALE, "FPS",
                value_x=PC_COL_PUMP, unit_x=PC_COL_PUMP_UNIT)
        return
    if link.pc_bound == "C":
        unit, color = "CPU", CPU_COL
    elif link.pc_bound == "G":
        unit, color = "GPU", GPU_COL
    else:
        unit, color = "FPS", TEXT_BRIGHT
    _pc_row("FPS", y, FPS_COL, "{:4d}".format(fps), color, unit,
            value_x=PC_COL_PUMP, unit_x=PC_COL_PUMP_UNIT)


def _draw_frame_row(y, live):
    ms = link.pc_frame_ms if live else None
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
    dpi = _int_or_none(link.pc_dpi) if live else None
    batt = _int_or_none(link.pc_mouse_batt) if live else None
    rate = _int_or_none(link.pc_mouse_hz) if live else None
    if batt is None:
        batt_color = STALE
    elif link.pc_mouse_chg:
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
    # Small, and level with the tops of the capitals beside it: those start
    # two rows into the 16px font, the 8px font's at its first.
    _mtext(font_small, "IN", 6 * font_med.WIDTH + 2, y + 2, MOUSE_COL)
    _mtext(font_med, value, PC_BUF_W - len(value) * font_med.WIDTH, y, color)


def _draw_mouse_row(y, live):
    global _glitch
    minutes = mouse.left_min(live)
    face, glitch = (0, 0) if minutes is None else mouse.face()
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


# One drawer per bottom-row mode, in the order of rows.NAMES.
ROW_DRAW = (_draw_pump_row, _draw_fps_row, _draw_frame_row, _draw_mouse_row)


def draw_pc_panel():
    """Returns True if the buffer changed and needs blitting."""
    global last_pc_key, _glitch

    live = link.pc_link_fresh()
    row_mode = rows.mode
    banner = rows.banner_ms > 0
    # Only what the current mode actually shows goes in the key. A frame rate
    # moving while the row is on the pump is not a reason to redraw, and at
    # 250ms a tick that would otherwise be most of them.
    if banner:
        bottom = None
    elif row_mode == ROW_PUMP:
        bottom = (_int_or_none(link.pc_pump),)
    elif row_mode == ROW_FPS:
        bottom = (_int_or_none(link.pc_fps), link.pc_bound)
    elif row_mode == ROW_FRAME:
        bottom = (None if link.pc_frame_ms is None else round(link.pc_frame_ms, 1),)
    else:
        minutes = mouse.left_min(live)
        bottom = (_int_or_none(link.pc_dpi), _int_or_none(link.pc_mouse_batt),
                  link.pc_mouse_chg, _int_or_none(link.pc_mouse_hz), minutes,
                  None if minutes is None else mouse.face())

    pc_cpu, pc_gpu = link.pc_cpu, link.pc_gpu
    pc_cpu_w, pc_gpu_w = link.pc_cpu_w, link.pc_gpu_w
    key = (live, row_mode,
           None if pc_cpu is None else int(pc_cpu),
           None if pc_gpu is None else int(pc_gpu),
           None if pc_cpu_w is None else int(pc_cpu_w),
           None if pc_gpu_w is None else int(pc_gpu_w),
           bottom, tear.torn(TEAR_ROW), tear.torn(TEAR_HEADER))
    if key == last_pc_key:
        return False
    last_pc_key = key

    buf_fill(pc_buf, BG)

    _glitch = tear.torn(TEAR_HEADER)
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
            tear_rows(pc_buf, PC_BUF_W, y, 16, _glitch)

    y = PC_ROW_Y[2]
    _glitch = tear.torn(TEAR_ROW)
    (_draw_banner if banner else ROW_DRAW[row_mode])(y, live)
    if _glitch:
        tear_rows(pc_buf, PC_BUF_W, y, 16, _glitch)
    _glitch = 0
    return True
