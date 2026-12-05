# The bridge and tray app

[Documentation](README.md) · [Project README](../README.md)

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
| `--mouse` | Read a supported mouse's DPI, polling rate and battery level, for the bottom row |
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

The coolant options are covered in [Coolant temperature on the PC](coolant-sensor.md),
the deploy ones in [Updating the firmware](firmware-updates.md), and `--force` in
[Troubleshooting](troubleshooting.md).
