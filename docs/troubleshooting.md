# Troubleshooting

[Documentation](README.md) · [Project README](../README.md)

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
