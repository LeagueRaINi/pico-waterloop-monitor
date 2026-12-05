# Pico waterloop monitor documentation

[Project README](../README.md) · [Licence](../LICENSE)

| Page | What it covers |
| --- | --- |
| [The display](display.md) | the temperature and power graphs, the bottom header row and its four modes, how frame metrics and the limiting part are worked out, the mouse row and its battery estimate, standby, the four buttons and the graph windows |
| [Hardware and setup](setup.md) | the display, thermistor and pump wiring, flashing MicroPython, getting or building the bridge, the first deploy, HWiNFO shared memory, starting at login |
| [The bridge and tray app](bridge.md) | the tray icon and its menu, every command-line option, how sensors are picked |
| [Coolant temperature on the PC](coolant-sensor.md) | publishing the coolant reading to HWiNFO as a custom sensor for FanControl, and the failsafe when the reading goes away |
| [Updating the firmware](firmware-updates.md) | incremental deploys, the record kept on the device, verification, updating without stopping the display |
| [Wire protocol](protocol.md) | the update line the bridge sends, and the two questions it asks back |
| [Troubleshooting](troubleshooting.md) | symptoms and their causes, the USB vendor ID check |
| [Tuning](tuning.md) | the constants at the top of `firmware-src/monitor.py`, and choosing the row rotation on one device |
| [Development](development.md) | the Cargo workspace, reading HWiNFO's shared memory, building the firmware, its drawing code, the demo renderer |

The animation in the project README is rendered from the firmware by
[`tools/render_demo.py`](../tools/render_demo.py); see
[The demo animation](development.md#the-demo-animation).
