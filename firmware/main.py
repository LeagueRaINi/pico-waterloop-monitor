# The display program is monitor.mpy, compiled from firmware-src/monitor.py in
# the repository by tools/build_firmware.py. The Pico loads that bytecode as it
# is, rather than compiling the source itself - which it no longer has the
# memory to do and still run it.
try:
    import monitor
except ValueError as e:
    # What an .mpy file built for a newer MicroPython than this one says.
    if "mpy" in str(e):
        raise ValueError("monitor.mpy needs MicroPython 1.23 or newer") from e
    raise

monitor.main()
