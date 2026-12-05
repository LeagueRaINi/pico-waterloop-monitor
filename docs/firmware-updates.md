# Updating the firmware

[Documentation](README.md) · [Project README](../README.md)

`--deploy`, or **Update Pico** in the tray app, copies `firmware/` to the device; the
options that change how are listed under [Commands](bridge.md#commands).

A full copy is ~95 KB, mostly font tables and the display driver, which change roughly
never, and the REPL takes a kilobyte per round trip. So a deploy records what it sent —
sha256 and size per file — in `/.pico-deploy` **on the device**, and the next one uploads
only what differs. Changing the display program uploads the `.mpy` modules that changed.
The record lives on the Pico because the Pico is the thing whose contents are in
question, so any machine can update any device correctly.

The record is not trusted blindly: a file must also still be the size it claims, and
everything uploaded is hashed *by the Pico* and compared, so a truncated transfer fails
the deploy rather than leaving a broken display. `--verify` ignores the record and
rehashes everything; `--all` uploads regardless.

Reading any of that needs the REPL, and reaching the REPL stops `main.py`, which cannot
resume without a soft reset that empties the graphs. So an update first *asks* the running
display whether it already holds this exact set of files — if so, nothing is interrupted.
Firmware too old to answer, or a Pico already at a prompt, falls through to the REPL.
That question is `?M`, described in [Wire protocol](protocol.md).

Files a previous deploy put there and that no longer exist in `firmware/` are removed;
anything else on the device is left alone — a `monitor_settings.py`, say (see
[Tuning](tuning.md#choosing-the-rotation-on-one-device)).

> `--deploy` uses the copy compiled into the binary. When changing `firmware/`, rebuild
> first or pass `--firmware .\firmware`. The display program itself is built into
> `firmware/` from `firmware-src/`; see [Development](development.md#firmware).
