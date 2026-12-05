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
import sys
import time

import thermistor
from config import PC_TIMEOUT_MS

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

# How long the PC has been quiet, which is what standby goes by. Counted up by
# the main loop and zeroed whenever the PC speaks (or a button wakes the
# panel), rather than measured against ticks_ms.  time.ticks_diff is only
# meaningful for about six days, and a Pico on standby USB power outlives that
# easily.
idle_ms = 0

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
        coolant_c = thermistor.coolant_c
        sys.stdout.write(
            "W," + ("-" if coolant_c is None else "%.1f" % coolant_c) + "\n")
        return
    if question != "M":
        return
    if _deploy_id is None:
        _deploy_id = _hash_deploy_record()
    sys.stdout.write("M," + _deploy_id + "\n")


def handle_line(line):
    global pc_cpu, pc_gpu, pc_pump, pc_cpu_w, pc_gpu_w, pc_last_ms, idle_ms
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
    idle_ms = 0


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
                    handle_line(_rx_line)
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
