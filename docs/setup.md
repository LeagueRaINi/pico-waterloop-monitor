# Hardware and setup

[Documentation](README.md) · [Project README](../README.md)

## Hardware

| | |
| --- | --- |
| Display | Waveshare Pico LCD 2 — 320×240 ST7789, SPI1, `sck=10 mosi=11 cs=9 dc=8 rst=12 bl=13` |
| Thermistor | 10 kΩ NTC (B = 3435) on **GP26 / ADC0**, in a divider with a 10 kΩ fixed resistor to 3V3 |
| Pump tacho | Wired to the motherboard's CPU fan header, so HWiNFO can read it |

The thermistor calibration is set by constants in the firmware; see [Tuning](tuning.md).

## Setup

**1. Flash MicroPython** (1.23 or newer) — hold BOOTSEL, plug in, drop the `.uf2` from
[micropython.org](https://micropython.org/download/) onto the `RPI-RP2` drive.

**2. Get the bridge** — download the zip from the
[releases page](https://github.com/LeagueRaINi/pico-waterloop-monitor/releases) and extract it anywhere, or build it:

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

What the tray app shows and every option the bridge takes are in
[The bridge and tray app](bridge.md); how later deploys work is in
[Updating the firmware](firmware-updates.md).
