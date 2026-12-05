# Tuning

[Documentation](README.md) · [Project README](../README.md)

The constants in [`firmware-src/config.py`](../firmware-src/config.py):

| | |
| --- | --- |
| `WINDOW_SECONDS` `HISTORY_POINTS` | Graph timeframe, and points across it |
| `SAMPLE_PERIOD` `GRAPH_PERIOD_MS` | ADC and redraw periods |
| `PC_TIMEOUT_MS` `PUMP_MIN_RPM` | Staleness cutoff, and the RPM below which the pump reads red |
| `MOUSE_BATT_LOW` `MOUSE_BATT_CRIT` | Battery percentages at which the mouse's level turns warm, then red |
| `MOUSE_LEFT_SHOW_MIN` `MOUSE_LEFT_CRIT_MIN` `DRAIN_MIN_DROP` | Minutes left below which the mouse row shows the battery's time left, and below which that turns red; percent the battery has to fall before its rate is believed |
| `MOUSE_FACE_MS` `GLITCH_MS` | How long each of the mouse row's two faces lasts when there is no rotation time to halve, and how long a glitch lasts - between those, and as a held button acts |
| `ROW_ROTATE_MS` `ROW_ROTATION` | How long the bottom header row spends on each mode (`0`: only the button moves it), and which modes it rotates through, in order |
| `BUTTON_HOLD_MS` `BUTTON_WAKE_MS` | How long a button is held before it does its job, and before it wakes a dark panel |
| `STANDBY_AFTER_MS` | Unlinked time before the panel goes dark; `0` keeps it lit |
| `B` `R0` `R_FIXED` | Thermistor calibration |

A change takes rebuilding the firmware (see [Development](development.md#firmware)), then
a rebuild of the bridge or `--firmware .\firmware`, to reach the device; see
[Updating the firmware](firmware-updates.md).

## Choosing the rotation on one device

The rotation needs no rebuild: a `monitor_settings.py` at the root of the Pico's filesystem
(copied there with Thonny or `mpremote`) overrides it for that one device, and a deploy
leaves the file alone. Mode names are `PUMP`, `FPS`, `FRAME` and `MOUSE`:

```python
ROW_ROTATION = ("FPS", "MOUSE")
ROW_ROTATE_MS = 8000
```

Modes with nothing to show are still passed over, a stalled pump still takes the row, and
the button still reaches every mode.
