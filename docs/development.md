# Development

[Documentation](README.md) · [Project README](../README.md)

## Layout

`firmware/` is copied to the device root verbatim, which is why the tools sit
outside it. `pc/` is a Cargo workspace: `hwinfo` reads HWiNFO's shared memory on its own,
with no dependency on anything Pico-specific, and is reusable wherever HWiNFO readings are
wanted by themselves; `hwinfo-pico-bridge-core` is the sensor picking, sampling loop,
serial transport and firmware updater the two front ends share; `hwinfo-pico-bridge` and
`hwinfo-pico-bridge-tray` are just their thin `main.rs`. The bridge leans on mainstream
crates (`serialport`, `hidapi`, `tray-icon`, `winreg`, `sha2`, `base64`, `memchr`, `walkdir`,
`windows-sys`); the exception is [`hwinfo`](../pc/hwinfo/src/lib.rs), which walks HWiNFO's
shared memory directly because HWiNFO exposes a raw layout rather than an API. That block
is *packed*, not MSVC-aligned as the published headers suggest, so it strides by the
element sizes the header reports and decodes only the fixed prefix. Verified against
shared memory version 2 revision 1.

## HWiNFO's shared memory

It is mapped for the length of a read and no longer, which is not merely tidy. HWiNFO's
section is *named*, so one left open outlives the HWiNFO that created it — and a
restarting HWiNFO gets that same section back from `CreateFileMapping` whatever size it
asked for, then writes a sensor list that need not still fit. Holding the mapping across
an HWiNFO restart is therefore a way to crash HWiNFO rather than merely a way to read
stale data, and publishing a custom sensor is exactly what makes the list outgrow a block
sized before it existed.

Sensors resolve to table indices once and are rechecked each round: HWiNFO renumbers when
it rescans or a GPU wakes, and a stale index does not fail — it silently reports another
sensor's value. Pausing is a handshake for the same reason it exists: the tray waits for
the loop to confirm it has let go of the port before anything else opens it.

## Firmware

The display program's source is [`firmware-src/`](../firmware-src/): `monitor.py` is the
main loop, and the top of it lists what each of the other modules does. The Pico runs
each module as `firmware/<name>.mpy`, bytecode compiled ahead of time, and
`firmware/main.py` imports `monitor`: compiling 75 KB of source on the device needs more
free memory, all at once, than it has left over once the program is running. After
editing it:

```bash
pip install mpy-cross==1.28.0.post2
python tools/build_firmware.py
```

The compiler is pinned so the same source always gives the same bytes, and CI fails if
a committed `.mpy` does not match its source, or has no source left. Its output loads on
MicroPython 1.23 and newer.

The firmware's drawing primitives are `@micropython.viper`, and allocate nothing per call.
Buffers are RGB565 big-endian while the RP2040 is little-endian, so a pixel is one 16-bit
store of a byte-swapped value.

Fonts under `firmware/lib/st7789/romfonts/` were trimmed to the three sizes `screen.py`
imports, and to printable ASCII; the full set is at
[russhughes/st7789py_mpy](https://github.com/russhughes/st7789py_mpy).

## The demo animation

The animation in the [project README](../README.md) is the firmware itself, run on desktop
Python by [`tools/render_demo.py`](../tools/render_demo.py): the same main loop, drawing
code and font rasteriser as the device, against synthetic data on a simulated clock and a
scripted set of button presses, with only the SPI/GPIO calls stubbed out — so it can't
drift from what's actually on the panel. [`tools/render_preview.py`](../tools/render_preview.py)
draws a single still frame, with any bottom-row mode. Both live outside `firmware/`
because the Rust bridge's `include_dir!` copies that whole directory to the device
verbatim. Re-run them after any display change:

```bash
pip install pillow
python tools/render_demo.py
python tools/render_preview.py preview.png --row mouse
```
