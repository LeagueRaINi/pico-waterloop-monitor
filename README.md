# Pico waterloop monitor

A Raspberry Pi Pico with a Waveshare Pico LCD 2 (320×240, ST7789) showing custom-loop
coolant temperature from an NTC thermistor, alongside CPU and GPU hotspot temperatures,
power, pump RPM and frame metrics pulled from HWiNFO on the PC. The coolant reading can go back the
other way too, as an HWiNFO custom sensor, so Windows can run the radiator fans off the
water rather than off silicon — see [Coolant temperature on the PC](#coolant-temperature-on-the-pc).

![The display running: coolant, CPU/GPU readout and graphs updating, the bottom row
rotating through its modes, and the buttons zooming the graphs, pinning the row and
putting the panel to sleep](docs/demo.gif)

That is the firmware itself, run on desktop Python by
[`tools/render_demo.py`](tools/render_demo.py): the same main loop, drawing code and font
rasteriser as the device, against synthetic data on a simulated clock, with only the
SPI/GPIO calls stubbed out — so it can't drift from what's actually on the panel. The strip
underneath shows which button is held; quiet stretches play at four times speed. Re-run it
after any display change, and use `render_preview.py` for a single still frame:

```bash
pip install pillow
python tools/render_demo.py
python tools/render_preview.py preview.png --row mouse
```

## Why

Most enthusiast boards expose a thermistor header. Mine does not — and coolant temperature
is the one number that tells you how a loop is actually doing, since CPU and GPU move with
load second to second while the water tells you whether the radiators are keeping up.

A Pico has an ADC, so it reads the thermistor itself. It has no network, but it is plugged
into the PC for power anyway and MicroPython presents that USB port as a serial console —
so a small Windows program pushes HWiNFO's readings down the same cable.

## What it shows

Two panels over a shared 30-minute clock, 10-second buckets, newest pinned to the right.

- **Temperatures** — coolant, CPU and GPU. Two scales: silicon down the left, coolant down
  the right in its own colour, so a couple of degrees of water is not squashed flat by tens
  of degrees of silicon. Where coolant crosses a silicon line it blends into it rather
  than covering it.
- **Power** — CPU package and GPU board power, directly below on the same time axis, so
  load and its effect on the water line up vertically.

CPU and GPU labels carry their trace colours, so neither graph needs a legend. Pump RPM
turns red below 300. With no PC link the coolant half still works and the PC rows grey out.
A thermistor that has come unplugged or shorted reads as dashes, not as the absurd
temperature the bare divider works out to.

### The bottom header row

The header holds three rows and coolant, CPU and GPU are not negotiable, so the third
takes turns rather than splitting into a fourth too small to read across the room. Left
alone it rotates, eight seconds a mode:

| | |
| --- | --- |
| **PUMP** | Pump RPM, red below 300. The one the loop itself cares about |
| **FPS** | Current frame rate, in the colour of whatever is limiting it, with the unit slot naming that part — `CPU` or `GPU`. Plain, and captioned `FPS`, when neither is saturated |
| *(unlabelled)* | 1% low, current and 99th percentile. Warm / bright / dim, left to right, low to high — three full-size numbers is the whole row, which is why this one has no caption |
| **FRAME** | Frame time in milliseconds |
| `DPI` · `HZ` · `%` | The mouse's DPI, polling rate and battery level, when the bridge is run with `--mouse`. No label here either: each number carries its unit, and the two settings are written in thousands — `1.6K`, `4K`. The level is green while charging, warm from 20% down and red from 10% |

Only modes with something to show get a turn. With nothing rendering, or PresentMon off,
and no mouse being read, that is the pump alone, so an idle desktop never rotates onto a
row of dashes — and a game that is closed mid-turn gives the row back at once. A stalled
pump holds the row for as long as it stays stalled, since an alarm that is rotated out of
sight most of the time is not much of one.

One of the top buttons takes over: the first press pins the row to the pump, each press
after that steps to the next mode, and the press after the last hands it back to the
rotation — `ROTATING` stays across the middle of the screen for a moment when it does,
since going back to it need not change what the row is showing. A pinned mode shows
dashes when it has nothing to show.

The frame metrics come from HWiNFO's PresentMon capture, which publishes one sensor per
presenting process. The bridge reports whichever is actually driving the GPU — per-frame
GPU busy time times frame rate, so a browser scrolling at 240 fps does not outrank a game
at 90 — and never the desktop compositor. `--fps <text>` pins a process by name instead.

"CPU-limited" and "GPU-limited" are decided per frame rather than off utilisation
percentages: whichever side is busy for at least 95% of the frame is the one holding it
back. When neither is, the frame rate is being held by something else — a cap or vsync —
which is a third answer, not a quieter version of either of the first two.

One caveat, shared with every tool built on these counters: PresentMon charges the gap
between frames of a *capped* application to CPU busy time rather than to a wait, so a
vsynced 60 fps app reads as CPU-limited. Nothing in the data tells that apart from a real
CPU limit. It is right where it matters — an application rendering as fast as it can.

The mouse row is the mouse in your hand: the DPI of the stage in use, the polling rate and
the battery level, read by the bridge when it is run with `--mouse`. None of them is
something HWiNFO or Windows
knows — a 2.4 GHz receiver is not a Bluetooth device with a battery service, and nothing
standard says what a DPI setting is — so the bridge speaks the mouse's own HID protocol,
and only ever to ask: nothing it sends changes a setting. A mouse that has gone to sleep
stops answering, and the row drops out of the rotation until it is moved again.

The one mouse supported so far is the G-Wolves HSK Pro. It has been run through its 4K
receiver; its 8K receiver and its cable are listed on the strength of G-Wolves' own
configuration and are untested, which the bridge's log says when it finds one. The
protocol is as documented by [OpenMouse](https://github.com/OpenMouse-Project/mouse-protocol).
A mouse is one table row where its protocol is already spoken and one file where it is
not — see [`mouse/`](pc/hwinfo-pico-bridge-core/src/mouse/mod.rs).

After five minutes without PC data the panel goes dark — the backlight is what ages here
and most of what the board draws. Sampling carries on while it is off, so waking shows a
real 30 minutes rather than an empty graph. PC data returning wakes it, as does any of the
four buttons. A Pico that has *never* heard from a PC is left alone: that is standalone
use, where blanking would just look broken.

The bottom-right button cycles the temperature and power graphs through four windows —
30 minutes, 15 minutes, 5 minutes, 30 seconds — each stretched across the same graph
width. The three longer ones are trailing slices of the same history already being
collected; the 30-second one draws from a small dedicated 1-second-resolution buffer,
since 10-second buckets would give it only 3 points. Which window is active shows in the
power graph's top-right corner. Bottom-left blanks the panel immediately instead of
waiting out the idle timeout. One of the top two pins and steps the bottom header row, as
described above; the remaining one just wakes it, like any button did before.

A button does its job once it has been held for a little over half a second, and shows
it: a box across the middle of the screen names what is about to happen — `ZOOM 15m`,
`SLEEP`, the row mode coming next — over a bar that fills as the hold goes on. Letting go
before the bar is full does nothing. While dark, all four are equivalent: a short press
of any wakes the panel, and only the press after that does its own job.

## Hardware

| | |
| --- | --- |
| Display | Waveshare Pico LCD 2 — 320×240 ST7789, SPI1, `sck=10 mosi=11 cs=9 dc=8 rst=12 bl=13` |
| Thermistor | 10 kΩ NTC (B = 3435) on **GP26 / ADC0**, in a divider with a 10 kΩ fixed resistor to 3V3 |
| Pump tacho | Wired to the motherboard's CPU fan header, so HWiNFO can read it |

## Setup

**1. Flash MicroPython** (1.23 or newer) — hold BOOTSEL, plug in, drop the `.uf2` from
[micropython.org](https://micropython.org/download/) onto the `RPI-RP2` drive.

**2. Get the bridge** — download the zip from the
[releases page](../../releases) and extract it anywhere, or build it:

```bash
cargo build --release --manifest-path pc/Cargo.toml
```

**3. Copy the firmware to the Pico.** `firmware/` is baked into both binaries, so this
needs nothing else present — no Python, no `mpremote`, no Thonny.

```powershell
hwinfo-pico-bridge.exe --deploy
```

**4. Enable HWiNFO shared memory** — Settings → Main Settings → **Shared Memory Support**.
That is a registered-version feature, and is how the bridge reads sensors. Leave HWiNFO
running; "Sensors-only" with auto-start is convenient.

**5. Run it at login.** This writes `HwinfoPicoBridge` to `HKCU\...\CurrentVersion\Run`, so
the tray app starts in your own session — a real service would sit in session 0 with no
desktop for the icon. Sensor options given alongside are recorded too.

```powershell
hwinfo-pico-bridge.exe --install
```

## The tray app

| Icon | |
| --- | --- |
| Teal | Data flowing to the Pico |
| Amber | HWiNFO is fine, the Pico link is not |
| Red | HWiNFO is unavailable |
| Grey | Paused, or busy updating the Pico |

Hover for live readings. Right-click for:

| | |
| --- | --- |
| **Pause** / **Resume** | Releases the serial port, so Thonny or a terminal can have the device without closing the app |
| **Update Pico** | Deploys this build's firmware, pausing and resuming around itself |
| **Exit** | Declines while an update is in flight |

> Windows 11 hides new tray icons in the overflow (`^`) area. To pin it: Settings →
> Personalization → Taskbar → Other system tray icons.

## Coolant temperature on the PC

The thermistor is on the Pico, so nothing on the PC can see the water. That is a shame,
because it is the number worth driving radiator fans from: silicon temperature is
downstream of the coolant and jumps around with load, while the water is what says
whether the radiators are keeping up.

`--coolant-sensor` asks the Pico for its reading each round and publishes it as an
HWiNFO **custom sensor**, which puts it in front of everything that already reads
HWiNFO — FanControl's HWiNFO plugin included.

```powershell
hwinfo-pico-bridge.exe --coolant-sensor
```

It shows up as **Pico Waterloop: Coolant**, and lives at
`HKCU\Software\HWiNFO64\Sensors\Custom\Pico Waterloop\Temp0`. The value published is
the smoothed one on the display, not a raw sample, which is what a fan curve wants.

Two one-time steps, because neither program looks twice:

1. **Restart HWiNFO.** It enumerates custom sensors when its own sensors start and never
   again, so a sensor created while it was running is not there yet.
2. **Restart FanControl**, which likewise reads HWiNFO's sensor list at startup. Then
   add a fan curve on `Coolant`.

After that it updates once a second and neither needs restarting again. The registry
keys are deliberately *not* removed on exit, for the same reason: with nothing there,
HWiNFO would find nothing to enumerate at the next boot.

The Pico has to be running firmware that knows the question — `--deploy` this build's if
it is not. An older one simply never answers; the bridge says so once, and from then on
asks only every half a minute, in case the device was merely slow to start.

To have it run this way at login, register it alongside the other options:

```powershell
hwinfo-pico-bridge.exe --install --coolant-sensor
```

### When the reading goes away

A fan curve cannot tell a frozen number from a steady one. Left publishing the last
reading after the Pico stopped answering, an unplugged cable mid-game would look exactly
like a loop that had settled — and the fans would idle while the water climbed.

So after 30 seconds without a reading the sensor publishes **60 °C** instead: above
anything a working loop reaches, so any curve built on real coolant temperatures runs
the fans up, and loud enough to be noticed. The same value is left behind when the
bridge exits. `--coolant-failsafe <C>` picks a different one, and
`--no-coolant-failsafe` leaves the last real reading standing instead.

Short gaps are not losses: a pause — the tray handing the port to the updater — does not
count at all, and neither does the occasional round the Pico spends drawing rather than
answering. A bridge killed outright, from Task Manager or with Ctrl-C, gets no chance to
write anything and leaves whatever was last published.

## Commands

The console binary does the lot and `-h` lists it all; the tray one takes the sensor
options only.

| | |
| --- | --- |
| `--list` | Every temperature, fan and power sensor HWiNFO exposes |
| `--cpu` `--gpu` `--pump` `--cpu-power` `--gpu-power` | Override a sensor by label |
| `--fps <text>` | Report frame metrics for this process, rather than whichever is using the most GPU |
| `--port COMn` `--interval <secs>` `--dry-run` `--force` | |
| `--coolant-sensor` | Publish the Pico's coolant reading to HWiNFO as a custom sensor |
| `--coolant-failsafe <C>` `--no-coolant-failsafe` | What that sensor says when the reading is lost |
| `--mouse` | Read a supported mouse's DPI and battery level, for the bottom row |
| `--install` `--uninstall` `--status` | Start-at-login registration |
| `-V` | Which build this is |
| `--deploy` `--deploy-list` `--deploy-reset` | Firmware on the device |
| `--firmware <dir>` | Deploy a working copy instead of the built-in one |
| `--all` `--verify` `--no-reset` | Deploy modifiers |

Sensors are picked automatically — hotspot readings, whole-package power, and GPU *board*
power rather than chip power, since the coolant sees everything the card dissipates. On
AMD, `CPU (Tctl/Tdie)` **is** the hotspot; `CPU IOD Hotspot` is deliberately not preferred.

Only one program can hold the serial port, so pause the tray app before deploying from the
console — or use its **Update Pico** item, which does that for you.

## Updating the firmware

A full copy is ~95 KB, mostly font tables and the display driver, which change roughly
never, and the REPL takes a kilobyte per round trip. So a deploy records what it sent —
sha256 and size per file — in `/.pico-deploy` **on the device**, and the next one uploads
only what differs.
Changing the display program uploads `monitor.mpy`. The record lives on the Pico because
the Pico is the thing whose contents are in question, so any machine can update any device
correctly.

The record is not trusted blindly: a file must also still be the size it claims, and
everything uploaded is hashed *by the Pico* and compared, so a truncated transfer fails
the deploy rather than leaving a broken display. `--verify` ignores the record and
rehashes everything; `--all` uploads regardless.

Reading any of that needs the REPL, and reaching the REPL stops `main.py`, which cannot
resume without a soft reset that empties the graphs. So an update first *asks* the running
display whether it already holds this exact set of files — if so, nothing is interrupted.
Firmware too old to answer, or a Pico already at a prompt, falls through to the REPL.

Files a previous deploy put there and that no longer exist in `firmware/` are removed;
anything else on the device is left alone.

> `--deploy` uses the copy compiled into the binary. When changing `firmware/`, rebuild
> first or pass `--firmware .\firmware`.

The display program's source is [`firmware-src/monitor.py`](firmware-src/monitor.py). The
Pico runs it as `firmware/monitor.mpy`, bytecode compiled ahead of time: compiling 75 KB of
source on the device needs more free memory, all at once, than it has left over once the
program is running. After editing it:

```bash
pip install mpy-cross==1.28.0.post2
python tools/build_firmware.py
```

CI fails if the committed `monitor.mpy` does not match the source.

## Wire protocol

One ASCII line per update, to the Pico's USB serial console. `-` means unavailable, and
trailing fields may be missing entirely, so an older bridge still drives current firmware.
After 8 seconds of silence the display greys the PC rows and breaks the graph line rather
than inventing values.

```
T,<cpu>,<gpu>,<pump>,<cpuW>,<gpuW>,<fps>,<low>,<high>,<frameMs>,<bound>,<dpi>,<mouseBatt>,<mouseChg>,<mouseHz>\n

e.g.  T,64.5,71.0,1532,142,318,144,98,171,6.9,G,1600,87,-,4000
      T,64.5,71.0,1532,142,318                  (an older bridge; frame modes show dashes)
```

`<bound>` is `C`, `G` or `-` for which of the two is limiting the frame rate. `<dpi>`,
`<mouseBatt>` and `<mouseHz>` are the mouse's DPI, battery percentage and polling rate, and
`<mouseChg>` is `C` while it is charging; all four are `-` unless the bridge is reading a
mouse. Every field after `<gpuW>` was appended rather than inserted, which is what lets a
display running older firmware go on working against a bridge that has learned to send
more.

Two questions go the other way, on the same link. The updater asks the first, so that an
update with nothing to send does not have to stop the display to discover that; the
second is how the coolant reading reaches Windows, since the thermistor is on the device
and nothing on the PC can see it. Asking, rather than having the Pico volunteer it,
keeps the link silent for a bridge that does not want it.

```
?M   ->   M,<sha256 of the deploy record>      or   M,-
?W   ->   W,<coolant celsius>                  or   W,-
```

## Troubleshooting

| Symptom | Cause |
| --- | --- |
| `access denied` on the COM port | Something else holds it. Pause the tray app, or use **Update Pico** |
| `HWiNFO shared memory not found` | HWiNFO isn't running, or Shared Memory Support is off |
| Display shows `--` but the bridge says connected | The Pico is at the REPL, not running `main.py`. Use `--deploy-reset` |
| A deploy says "already up to date" but the display is wrong | The record disagrees. `--verify` rechecks it; `--all` skips it |
| No tray icon after login | Probably in the overflow area. Confirm with `--status` |
| `No Pico found` | Not enumerated as USB serial — check the cable carries data, and that MicroPython is flashed |
| No `Pico Waterloop` sensor in HWiNFO | It was already running when the sensor was created. Restart HWiNFO, then FanControl |
| The coolant sensor exists but never changes | The bridge is running without `--coolant-sensor`. Check the Run key, or re-run `--install --coolant-sensor` |
| HWiNFO dies at startup while the bridge is running | A bridge older than this one holds HWiNFO's shared memory open, so a restarting HWiNFO reuses a block too small for its sensor list. Update the bridge |
| Coolant sensor stuck at 60 °C | That is the failsafe: the bridge is running but has had no reading for 30 seconds |
| `the Pico is not answering ?W` | Firmware older than the question. `--deploy` this build's |
| The frame modes always show `--` | Nothing is presenting, or HWiNFO's PresentMon capture is off. `--list` shows a `PresentMon [...]` sensor per process when it is on |
| The frame modes follow the wrong program | Something else is using more GPU than the game. Pin it with `--fps <name>` |
| The mouse row never appears | The bridge is running without `--mouse`, the mouse is asleep, or it is not a supported one. The console build's log names the mouse it found |

A port is only written to if enumeration reports it as USB vendor ID `2E8A`, so a wrong
`--port` cannot spray text at whatever else owns it. `--force` overrides.

## Tuning

Constants at the top of [`firmware-src/monitor.py`](firmware-src/monitor.py) (rebuild
`monitor.mpy` afterwards, as above):

| | |
| --- | --- |
| `WINDOW_SECONDS` `HISTORY_POINTS` | Graph timeframe, and points across it |
| `SAMPLE_PERIOD` `GRAPH_PERIOD_MS` | ADC and redraw periods |
| `PC_TIMEOUT_MS` `PUMP_MIN_RPM` | Staleness cutoff, and the RPM below which the pump reads red |
| `MOUSE_BATT_LOW` `MOUSE_BATT_CRIT` | Battery percentages at which the mouse's level turns warm, then red |
| `ROW_ROTATE_MS` `ROW_ROTATION` | How long the bottom header row spends on each mode (`0`: only the button moves it), and which modes it rotates through, in order |
| `BUTTON_HOLD_MS` `BUTTON_WAKE_MS` | How long a button is held before it does its job, and before it wakes a dark panel |
| `STANDBY_AFTER_MS` | Unlinked time before the panel goes dark; `0` keeps it lit |
| `B` `R0` `R_FIXED` | Thermistor calibration |

The rotation needs no rebuild: a `monitor_settings.py` at the root of the Pico's filesystem
(copied there with Thonny or `mpremote`) overrides it for that one device, and a deploy
leaves the file alone. Mode names are `PUMP`, `FPS`, `RANGE`, `FRAME` and `MOUSE`:

```python
ROW_ROTATION = ("FPS", "MOUSE")
ROW_ROTATE_MS = 8000
```

Modes with nothing to show are still passed over, a stalled pump still takes the row, and
the button still reaches every mode.

## Notes

`firmware/` is copied to the device root verbatim, which is why the tools sit
outside it. `pc/` is a Cargo workspace: `hwinfo` reads HWiNFO's shared memory on its own,
with no dependency on anything Pico-specific, and is reusable wherever HWiNFO readings are
wanted by themselves; `hwinfo-pico-bridge-core` is the sensor picking, sampling loop,
serial transport and firmware updater the two front ends share; `hwinfo-pico-bridge` and
`hwinfo-pico-bridge-tray` are just their thin `main.rs`. The bridge leans on mainstream
crates (`serialport`, `hidapi`, `tray-icon`, `winreg`, `sha2`, `base64`, `memchr`, `walkdir`,
`windows-sys`); the exception is [`hwinfo`](pc/hwinfo/src/lib.rs), which walks HWiNFO's
shared memory directly because HWiNFO exposes a raw layout rather than an API. That block
is *packed*, not MSVC-aligned as the published headers suggest, so it strides by the
element sizes the header reports and decodes only the fixed prefix. Verified against
shared memory version 2 revision 1.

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

The firmware's drawing primitives are `@micropython.viper`, and allocate nothing per call.
Buffers are RGB565 big-endian while the RP2040 is little-endian, so a pixel is one 16-bit
store of a byte-swapped value.

Fonts under `firmware/lib/st7789/romfonts/` were trimmed to the three sizes `monitor.py`
imports, and to printable ASCII; the full set is at
[russhughes/st7789py_mpy](https://github.com/russhughes/st7789py_mpy).

## Licence

MIT — see [LICENSE](LICENSE). Includes the MIT-licensed st7789py driver by Russ Hughes and
Ivan Belokobylskiy.
