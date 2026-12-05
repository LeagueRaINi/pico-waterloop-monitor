# =========================================================
# THE TUNABLE CONSTANTS
#
# Everything a person might reasonably want to change about how the display
# behaves, in one place: the thermistor's calibration, the graph window, the
# periods and timeouts, the buttons and the glitch. Layout and colours live
# with the screen, in screen.py.
#
# The other modules import what they use from here by name. Nothing reassigns
# any of these at run time; a Pico's own monitor_settings.py overrides the
# row rotation in rows.py, which keeps the result there.
# =========================================================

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
TICK_MS         = int(SAMPLE_PERIOD * 1000)
GRAPH_PERIOD_MS = 2000          # graph panel redraw period
PC_TIMEOUT_MS   = 8000          # no serial data for this long -> "NO DATA"
STANDBY_AFTER_MS = 5 * 60 * 1000    # dark after this long unlinked; 0 disables
ROW_ROTATE_MS   = 8000          # bottom row's time on each mode; 0 = button only
ROTATING_MS     = 1500          # how long ROTATING stays in the row once it is so
BUTTON_POLL_MS  = 25            # how often the buttons are looked at
BUTTON_HOLD_MS  = 600           # how long one is held before it does its job
BUTTON_WAKE_MS  = 100           # how long one is held to wake a dark panel
BUTTON_RELEASE_MS = 100         # how long one reads released before it is let go
# The mouse row's two faces, settings and level and then the battery's time
# left, get half of ROW_ROTATE_MS each, so one turn of the row shows both.
# Without a rotation time they get this long each.
MOUSE_FACE_MS   = 4000
GLITCH_MS       = 400           # a corrupted handover, between faces or as a button acts
GLITCH_STEPS    = 8             # frames in it
GLITCH_MAX      = GLITCH_STEPS // 2     # how torn anything gets, at worst

# What the bottom row steps through by itself, in this order, ROW_ROTATE_MS
# apiece - by the names rows.py gives its modes, which are the names a
# monitor_settings.py uses too. A mode with nothing to show is passed over, so
# with no game running and no mouse being read this is the pump and nothing
# else - see rows.rotate. The button reaches every mode whatever is listed
# here.
ROW_ROTATION = ("PUMP", "FPS", "FRAME", "MOUSE")

# =========================================================
# THRESHOLDS
# =========================================================
PUMP_MIN_RPM       = 300        # below this the pump is considered stalled
MOUSE_BATT_LOW     = 20         # percent: at or below this the level turns warm
MOUSE_BATT_CRIT    = 10         # and at or below this, red
# How long the mouse's battery has left, worked out in mouse.py.
MOUSE_LEFT_SHOW_MIN = 5 * 60    # below this many minutes it takes turns in the row
MOUSE_LEFT_CRIT_MIN = 60        # and below this, it is red
DRAIN_MIN_DROP     = 3          # percent fallen before a rate is believed
