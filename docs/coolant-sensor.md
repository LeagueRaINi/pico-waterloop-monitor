# Coolant temperature on the PC

[Documentation](README.md) · [Project README](../README.md)

The thermistor is on the Pico, so nothing on the PC can see the water. That is a shame,
because it is the number worth driving radiator fans from: silicon temperature is
downstream of the coolant and jumps around with load, while the water is what says
whether the radiators are keeping up.

`--coolant-sensor` asks the Pico for its reading each round and publishes it as an
HWiNFO **custom sensor**, which puts it in front of everything that already reads
HWiNFO — FanControl's HWiNFO plugin included.

```powershell
hwinfo-pico-bridge.exe --coolant-sensor
```

It shows up as **Pico Waterloop: Coolant**, and lives at
`HKCU\Software\HWiNFO64\Sensors\Custom\Pico Waterloop\Temp0`. The value published is
the smoothed one on the display, not a raw sample, which is what a fan curve wants.

Two one-time steps, because neither program looks twice:

1. **Restart HWiNFO.** It enumerates custom sensors when its own sensors start and never
   again, so a sensor created while it was running is not there yet.
2. **Restart FanControl**, which likewise reads HWiNFO's sensor list at startup. Then
   add a fan curve on `Coolant`.

After that it updates once a second and neither needs restarting again. The registry
keys are deliberately *not* removed on exit, for the same reason: with nothing there,
HWiNFO would find nothing to enumerate at the next boot.

The Pico has to be running firmware that knows the question — `--deploy` this build's if
it is not. An older one simply never answers; the bridge says so once, and from then on
asks only every half a minute, in case the device was merely slow to start.

To have it run this way at login, register it alongside the other options:

```powershell
hwinfo-pico-bridge.exe --install --coolant-sensor
```

The question itself is `?W`, described in [Wire protocol](protocol.md).

## When the reading goes away

A fan curve cannot tell a frozen number from a steady one. Left publishing the last
reading after the Pico stopped answering, an unplugged cable mid-game would look exactly
like a loop that had settled — and the fans would idle while the water climbed.

So after 30 seconds without a reading the sensor publishes **60 °C** instead: above
anything a working loop reaches, so any curve built on real coolant temperatures runs
the fans up, and loud enough to be noticed. The same value is left behind when the
bridge exits. `--coolant-failsafe <C>` picks a different one, and
`--no-coolant-failsafe` leaves the last real reading standing instead.

Short gaps are not losses: a pause — the tray handing the port to the updater — does not
count at all, and neither does the occasional round the Pico spends drawing rather than
answering. A bridge killed outright, from Task Manager or with Ctrl-C, gets no chance to
write anything and leaves whatever was last published.
