# The display

[Documentation](README.md) · [Project README](../README.md)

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
alone it rotates, five seconds a mode:

![The four bottom-row modes: pump RPM, frame rate, the low/current/high spread, and frame
time](row-modes.png)

| | |
| --- | --- |
| **PUMP** | Pump RPM, red below 300. The one the loop itself cares about |
| **FPS** | Current frame rate, in the colour of whatever is limiting it, with the unit slot naming that part — `CPU` or `GPU`. Plain, and captioned `FPS`, when neither is saturated |
| *(unlabelled)* | 1% low, current and 99th percentile. Warm / bright / dim, left to right, low to high — three full-size numbers is the whole row, which is why this one has no caption |
| **FRAME** | Frame time in milliseconds |

Only modes with something to show get a turn. With nothing rendering, or PresentMon off,
that is the pump alone, so an idle desktop never rotates onto a row of dashes — and a
game that is closed mid-turn gives the row back at once. A stalled pump holds the row
for as long as it stays stalled, since an alarm that is rotated out of sight three
quarters of the time is not much of one.

The pips above the row's right edge are one per mode, the lit one being the mode on
screen. They are only there while the row is rotating by itself. One of the top buttons
takes over: the first press pins the row to the pump, each press after that steps to
the next mode, and the press after the last hands it back to the rotation — no pips
means pinned. A pinned frame mode shows dashes when nothing is rendering.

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
While dark, all four are equivalent: any press wakes the panel, and only the press after
that does its own job. A tap does not always register — buttons are debounced, so a
press has to be held for a couple hundred milliseconds, not just tapped.

How long the row spends on each mode and how long before standby are constants in the
firmware; see [Tuning](tuning.md).
