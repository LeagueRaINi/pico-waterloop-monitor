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
import micropython
import random
from array import array

from screen import BG, COLD, NORMAL, HOT, CRIT, TEXT_BRIGHT, MOUSE_COL, PUMP_COL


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


def buf_fill(buf, color, nbytes=None):
    if nbytes is None:
        nbytes = len(buf)
    _fill16(buf, 0, nbytes >> 1, color)


def buf_hline(buf, x, y, length, color, buf_w, buf_h):
    if not (0 <= y < buf_h):
        return
    x0 = x if x > 0 else 0
    x1 = x + length
    if x1 > buf_w:
        x1 = buf_w
    if x0 >= x1:
        return
    _fill16(buf, y * buf_w + x0, x1 - x0, color)


def buf_vrun(buf, x, y0, y1, color, buf_w, buf_h):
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


def buf_text(buf, font, string, x, y, fg, bg, buf_w, buf_h):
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


def buf_text_halo(buf, font, string, x, y, fg, halo, buf_w, buf_h):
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
        buf_text(buf, font, string, x + dx, y + dy, halo, None, buf_w, buf_h)
    buf_text(buf, font, string, x, y, fg, None, buf_w, buf_h)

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
# GLITCH
#
# What a torn part of the screen looks like - see tear.py for which part is
# torn, and how badly. The randomness is the global `random` module's, so the
# desktop tools can seed it and get the same frames every time.
# =========================================================
_GLITCH_COLS = (TEXT_BRIGHT, MOUSE_COL, CRIT, PUMP_COL)


def gtext(buf, bw, bh, font, text, x, y, color, amount):
    """
    buf_text, corrupted as far as `amount` (0 to GLITCH_MAX) says: that share
    of the characters swapped for others, in the wrong colour and a pixel or
    two off the line.
    """
    if not amount:
        buf_text(buf, font, text, x, y, color, BG, bw, bh)
        return
    odds = amount * 48                      # out of 256: up to three in four
    for ch in text:
        if ch != " " and random.getrandbits(8) < odds:
            buf_text(buf, font, chr(33 + random.getrandbits(6)), x,
                     y + random.getrandbits(2) - 1,
                     _GLITCH_COLS[random.getrandbits(2)], BG, bw, bh)
        else:
            buf_text(buf, font, ch, x, y, color, BG, bw, bh)
        x += font.WIDTH


@micropython.viper
def _reverse16(buf: ptr16, a: int, b: int):
    """Reverse pixels a to b inclusive, in place."""
    while a < b:
        t = buf[a]
        buf[a] = buf[b]
        buf[b] = t
        a += 1
        b -= 1


def _rotate16(buf, start, count, shift):
    """
    Rotate `count` pixels from `start` left by `shift`, in place: three
    reversals, so nothing is allocated - a torn graph does this a few dozen
    times a frame.
    """
    _reverse16(buf, start, start + shift - 1)
    _reverse16(buf, start + shift, start + count - 1)
    _reverse16(buf, start, start + count - 1)


def tear_rows(buf, bw, y, h, amount):
    """
    Shift bands of rows y to y + h sideways, wrapping round: more of them,
    and further, the larger `amount` is.
    """
    for _ in range(amount * (1 + h // 20)):
        top = y + random.getrandbits(8) % h
        shift = 2 + random.getrandbits(3) * amount
        if random.getrandbits(1):
            shift = bw - shift
        for row in range(top, min(top + 1 + random.getrandbits(2) * (1 + h // 32), y + h)):
            _rotate16(buf, row * bw, bw, shift)
