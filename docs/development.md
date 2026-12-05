# Development

[Documentation](README.md) · [Project README](../README.md)

## Layout

`firmware/` is copied to the device root verbatim, which is why the deploy script sits
outside it. `pc/` is a Cargo workspace: `hwinfo` reads HWiNFO's shared memory on its own,
with no dependency on anything Pico-specific, and is reusable wherever HWiNFO readings are
wanted by themselves; `hwinfo-pico-bridge-core` is the sensor picking, sampling loop,
serial transport and firmware updater the two front ends share; `hwinfo-pico-bridge` and
`hwinfo-pico-bridge-tray` are just their thin `main.rs`. The bridge leans on mainstream
crates (`serialport`, `tray-icon`, `winreg`, `sha2`, `base64`, `memchr`, `walkdir`,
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

The firmware's drawing primitives are `@micropython.viper`, and allocate nothing per call.
Buffers are RGB565 big-endian while the RP2040 is little-endian, so a pixel is one 16-bit
store of a byte-swapped value.

Fonts under `firmware/lib/st7789/romfonts/` were trimmed to the three sizes `main.py`
imports; the full set is at
[russhughes/st7789py_mpy](https://github.com/russhughes/st7789py_mpy).

## The preview image

The preview in the [project README](../README.md) is rendered straight from the firmware by
[`tools/render_preview.py`](../tools/render_preview.py) — same drawing code and font
rasteriser as the device, run against synthetic data on desktop Python with only the
SPI/GPIO calls stubbed out — so it can't drift from what's actually on the panel. It
lives outside `firmware/` because the Rust bridge's `include_dir!` copies that whole
directory to the device verbatim. Re-run it after any display change:

```bash
pip install pillow
python tools/render_preview.py
```
