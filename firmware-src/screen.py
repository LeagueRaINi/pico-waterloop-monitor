# =========================================================
# FRAME BUFFERS - BEFORE ANYTHING ELSE
#
# These three are most of the memory this program asks for, and the graph
# buffer is a single 46 KB block. The display driver and fonts imported
# below take a large bite of their own, after which there can be 46 KB free
# and no 46 KB *hole*. So they are claimed here, first, while the heap is as
# empty and as unbroken as it is ever going to be - which is why monitor.py
# imports this module before any other.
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

import st7789.st7789py as st7789
import st7789.config.tft_config as tft_config

import st7789.romfonts.vga1_8x8 as font_small
import st7789.romfonts.vga2_16x16 as font_med
import st7789.romfonts.vga2_bold_16x32 as font_big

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

# The bottom row cycles (see rows.py). Every mode right-aligns on the same
# 200px edge the two rows above do, so the column does not jump as it cycles.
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
    raise ValueError("the frame buffers at the top of screen.py no longer match the layout")

G1_BYTES = GRAPH_W * G1_H * 2
G2_BYTES = GRAPH_W * G2_H * 2
