# The display

[Documentation](README.md) · [Project README](../README.md)

![The display running: coolant, CPU/GPU readout and graphs updating, and the buttons
stepping the bottom row through its modes, zooming the graphs and putting the panel to
sleep](demo.gif)

It plays in real time. The strip under the panel shows which button is held: the row
button pins the row and steps it through every mode, ending on the mouse, which glitches
over to its battery's time left and back; the zoom button narrows the graphs to 30
seconds, then the panel is put to sleep and woken, and the last press hands the row back
to the rotation. See [The demo animation](development.md#the-demo-animation) for how it is
made.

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

## The bottom header row

The header holds three rows and coolant, CPU and GPU are not negotiable, so the third
takes turns rather than splitting into a fourth too small to read across the room. Left
alone it rotates, eight seconds a mode:

| | |
| --- | --- |
| **PUMP** | Pump RPM, red below 300. The one the loop itself cares about |
| **FPS** | Current frame rate, in the colour of whatever is limiting it, with the unit slot naming that part — `CPU` or `GPU`. Plain, and captioned `FPS`, when neither is saturated |
| **FRAME** | Frame time in milliseconds |
| `DPI` · `HZ` · `%` | The mouse's DPI, polling rate and battery level, when the bridge is run with `--mouse`. No label: each number carries its unit, and the two settings are written in thousands — `1.6K`, `4K`. The level is green while charging, warm from 20% down and red from 10%. When the battery has less than five hours left, the row glitches over to `CHARGE IN 4.2H` and back every few seconds — see [The mouse](#the-mouse) |

Only modes with something to show get a turn. With nothing rendering, or PresentMon off,
and no mouse being read, that is the pump alone, so an idle desktop never rotates onto a
row of dashes — and a game that is closed mid-turn gives the row back at once. A stalled
pump holds the row for as long as it stays stalled, since an alarm that is rotated out of
sight most of the time is not much of one. Which modes rotate can be chosen per device;
see [Tuning](tuning.md#choosing-the-rotation-on-one-device).

One of the top buttons takes over: the first press pins the row to the pump, each press
after that steps to the next mode, and the press after the last hands it back to the
rotation — the row says `ROTATING` for a moment when it does, since going back to it need
not change what the row is showing. A pinned mode shows dashes when it has nothing to
show.

## Frame metrics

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

## The mouse

The mouse row is the mouse in your hand: the DPI of the stage in use, the polling rate and
the battery level, read by the bridge when it is run with `--mouse`. None of them is
something HWiNFO or Windows knows — a 2.4 GHz receiver is not a Bluetooth device with a
battery service, and nothing standard says what a DPI setting is — so the bridge speaks the
mouse's own HID protocol, and only ever to ask: nothing it sends changes a setting. A mouse
that has gone to sleep stops answering, and the row drops out of the rotation until it is
moved again.

The one mouse supported so far is the G-Wolves HSK Pro. It has been run through its 4K
receiver; its 8K receiver and its cable are listed on the strength of G-Wolves' own
configuration and are untested, which the bridge's log says when it finds one. The
protocol is as documented by [OpenMouse](https://github.com/OpenMouse-Project/mouse-protocol).
A mouse is one table row where its protocol is already spoken and one file where it is
not — see [`mouse/`](../pc/hwinfo-pico-bridge-core/src/mouse/mod.rs).

The display works out how long the battery has left by itself. The level only moves in
whole percent, so it times the drops: from the first one after a charge to the latest,
counting only the time the mouse was awake and answering, since a mouse asleep or a PC
switched off is not drain. Once it has seen three percent go, and while the answer is under
five hours, the row takes turns: half of its turn in the rotation on DPI, rate and level,
then it corrupts — characters scrambling, bands of the row tearing sideways — into `CHARGE
IN` and the time left for the other half, warm, or red under an hour (`45M`). Pinned, or
with the rotation off, it keeps swapping at that pace (four seconds each without a rotation
time). The rate lives only in the Pico's memory, so a Pico that has lost power learns it
again; a charge restarts the measurement but keeps the last rate until the new one has
fallen far enough to replace it.

## Standby

After five minutes without PC data the panel goes dark — the backlight is what ages here
and most of what the board draws. Sampling carries on while it is off, so waking shows a
real 30 minutes rather than an empty graph. PC data returning wakes it, as does any of the
four buttons. A Pico that has *never* heard from a PC is left alone: that is standalone
use, where blanking would just look broken.

## The buttons

The bottom-right button cycles the temperature and power graphs through four windows —
30 minutes, 15 minutes, 5 minutes, 30 seconds — each stretched across the same graph
width. The three longer ones are trailing slices of the same history already being
collected; the 30-second one draws from a small dedicated 1-second-resolution buffer,
since 10-second buckets would give it only 3 points. Which window is active shows in the
power graph's top-right corner. Bottom-left blanks the panel immediately instead of
waiting out the idle timeout. One of the top two pins and steps the bottom header row, as
described above; the remaining one just wakes it, like any button did before.

A button does its job once it has been held for a little over half a second, and shows
it: whatever it is about to change starts to come apart — characters scrambling, bands of
it tearing sideways — worse the longer the hold goes on. The row button tears the bottom
row, zoom tears both graphs, sleep tears the whole screen. The moment it acts, the new
state glitches into place; letting go early lets it settle back as it was. While dark, all
four are equivalent: a short press of any wakes the panel, and only the press after that
does its own job.

How long the row spends on each mode and how long before standby are constants in the
firmware; see [Tuning](tuning.md).
