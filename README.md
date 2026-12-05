# Pico waterloop monitor

A Raspberry Pi Pico with a Waveshare Pico LCD 2 (320×240, ST7789) showing custom-loop
coolant temperature from an NTC thermistor, alongside CPU and GPU hotspot temperatures,
power, pump RPM and frame metrics pulled from HWiNFO on the PC. The coolant reading can go back the
other way too, as an HWiNFO custom sensor, so Windows can run the radiator fans off the
water rather than off silicon — see [Coolant temperature on the PC](docs/coolant-sensor.md).

![The display running: coolant, CPU/GPU readout and graphs updating, the bottom row
rotating through its modes, and the buttons zooming the graphs, pinning the row and
putting the panel to sleep](docs/demo.gif)

[Hardware and setup](docs/setup.md) · [Commands](docs/bridge.md#commands) ·
[Troubleshooting](docs/troubleshooting.md) · [Documentation](docs/README.md)

## Why

Most enthusiast boards expose a thermistor header. Mine does not — and coolant temperature
is the one number that tells you how a loop is actually doing, since CPU and GPU move with
load second to second while the water tells you whether the radiators are keeping up.

A Pico has an ADC, so it reads the thermistor itself. It has no network, but it is plugged
into the PC for power anyway and MicroPython presents that USB port as a serial console —
so a small Windows program pushes HWiNFO's readings down the same cable.

## Quick start

With the Pico [wired up](docs/setup.md#hardware) and running MicroPython 1.23 or newer, and HWiNFO
running with **Shared Memory Support** on, extract the zip from the
[releases page](https://github.com/LeagueRaINi/pico-waterloop-monitor/releases) anywhere and:

```powershell
# copy the display firmware to a Pico running MicroPython
hwinfo-pico-bridge.exe --deploy

# then start the tray app at login
hwinfo-pico-bridge.exe --install
```

Each step in full, including building the bridge yourself:
[docs/setup.md](docs/setup.md).

## Documentation

- [The display](docs/display.md): the graphs, the bottom header row and its
  modes, frame metrics, standby, the buttons.
- [Hardware and setup](docs/setup.md): wiring, MicroPython, the bridge, the
  first deploy, HWiNFO shared memory, starting at login.
- [The bridge and tray app](docs/bridge.md): tray icon and menu, every
  command-line option, sensor picking.
- [Coolant temperature on the PC](docs/coolant-sensor.md): the coolant
  reading as an HWiNFO custom sensor, and its failsafe.
- [Updating the firmware](docs/firmware-updates.md): incremental deploys and
  how they are checked.
- [Wire protocol](docs/protocol.md): what goes over the serial link, both
  ways.
- [Troubleshooting](docs/troubleshooting.md): symptoms and their causes.
- [Tuning](docs/tuning.md): the constants at the top of `firmware-src/monitor.py`, and
  choosing the row rotation on one device.
- [Development](docs/development.md): workspace layout, HWiNFO's shared
  memory, building the firmware, its drawing code, the demo renderer.

## Licence

MIT — see [LICENSE](LICENSE). Includes the MIT-licensed st7789py driver by Russ Hughes and
Ivan Belokobylskiy.
