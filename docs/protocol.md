# Wire protocol

[Documentation](README.md) · [Project README](../README.md)

One ASCII line per update, to the Pico's USB serial console. `-` means unavailable, and
trailing fields may be missing entirely, so an older bridge still drives current firmware.
After 8 seconds of silence the display greys the PC rows and breaks the graph line rather
than inventing values.

```
T,<cpu>,<gpu>,<pump>,<cpuW>,<gpuW>,<fps>,<low>,<high>,<frameMs>,<bound>,<dpi>,<mouseBatt>,<mouseChg>,<mouseHz>\n

e.g.  T,64.5,71.0,1532,142,318,144,98,171,6.9,G,1600,87,-,4000
      T,64.5,71.0,1532,142,318                  (an older bridge; frame modes show dashes)
```

`<low>` and `<high>` are the 1% low and 99th percentile frame rates; current firmware no
longer shows them, and an older one still does. `<bound>` is `C`, `G` or `-` for which of
the two is limiting the frame rate. `<dpi>`, `<mouseBatt>` and `<mouseHz>` are the mouse's
DPI, battery percentage and polling rate, and `<mouseChg>` is `C` while it is charging; all
four are `-` unless the bridge is reading a mouse. Every field after `<gpuW>` was appended
rather than inserted, which is what lets a display running older firmware go on working
against a bridge that has learned to send more.

## Questions from the bridge

Two questions go the other way, on the same link. The updater asks the first, so that an
update with nothing to send does not have to stop the display to discover that; the
second is how the coolant reading reaches Windows, since the thermistor is on the device
and nothing on the PC can see it. Asking, rather than having the Pico volunteer it,
keeps the link silent for a bridge that does not want it.

```
?M   ->   M,<sha256 of the deploy record>      or   M,-
?W   ->   W,<coolant celsius>                  or   W,-
```

What each answer is used for: [Updating the firmware](firmware-updates.md) and
[Coolant temperature on the PC](coolant-sensor.md).
