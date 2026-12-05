# Tuning

[Documentation](README.md) · [Project README](../README.md)

Constants at the top of [`firmware/main.py`](../firmware/main.py):

| | |
| --- | --- |
| `WINDOW_SECONDS` `HISTORY_POINTS` | Graph timeframe, and points across it |
| `SAMPLE_PERIOD` `GRAPH_PERIOD_MS` | ADC and redraw periods |
| `PC_TIMEOUT_MS` `PUMP_MIN_RPM` | Staleness cutoff, and the RPM below which the pump reads red |
| `ROW_ROTATE_MS` `ROW_ROTATION` | How long the bottom header row spends on each mode (`0`: only the button moves it), and which modes it rotates through, in order |
| `STANDBY_AFTER_MS` | Unlinked time before the panel goes dark; `0` keeps it lit |
| `B` `R0` `R_FIXED` | Thermistor calibration |

A change takes a rebuild of the bridge, or `--firmware .\firmware`, to reach the device;
see [Updating the firmware](firmware-updates.md).
