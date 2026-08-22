//! Publishing the loop's water temperature to Windows, as an HWiNFO custom
//! sensor.
//!
//! The thermistor is on the Pico, so nothing on the PC can see the one number
//! that says whether the radiators are keeping up. HWiNFO reads custom sensors
//! out of the registry, which is the cheapest way to put the reading in front
//! of everything that already reads HWiNFO — FanControl's HWiNFO plugin among
//! them, which is the point of this: radiator fans should follow the water,
//! not the silicon they lag behind.
//!
//! HWiNFO enumerates these keys when its sensors start and not again, so they
//! are created up front and left behind on the way out. Tidying them away
//! would leave HWiNFO nothing to find at the next boot, and the sensor would
//! quietly stop existing.

use std::time::{Duration, Instant};
use winreg::enums::HKEY_CURRENT_USER;
use winreg::RegKey;

/// Where HWiNFO looks. Anything under here becomes a device in its sensor
/// list, and `Temp0` is its name for the first temperature that device has.
const CUSTOM_ROOT: &str = r"Software\HWiNFO64\Sensors\Custom";
const DEVICE: &str = "Pico Waterloop";
const ENTRY: &str = "Temp0";
const SENSOR: &str = "Coolant";
const VALUE: &str = "Value";

/// Written when the reading has been gone for `GRACE`.
///
/// Well above anything a working loop reaches, so a curve built on the real
/// range runs the radiator fans up. A fan curve cannot tell a frozen number
/// from a steady one, and a stale reading of a cold loop is the failure that
/// cooks it, so the failure is made loud rather than silent.
pub const DEFAULT_FAILSAFE: f64 = 60.0;

/// How long the last reading stands before that happens. Long enough to cover
/// a reconnect, or a round the Pico spent drawing rather than answering; short
/// enough that nothing runs on stale data for long.
const GRACE: Duration = Duration::from_secs(30);

/// Bounds a reading has to be inside to be published at all — the same ones
/// the wire format applies in the other direction.
fn sane(reading: Option<f64>) -> Option<f64> {
    reading.filter(|c| c.is_finite() && (-50.0..=150.0).contains(c))
}

/// When a reading stops being worth republishing, and what takes its place.
///
/// Split out from the registry half because this is the part with a rule in
/// it, and the rule decides how a radiator behaves when something breaks.
struct Clock {
    /// `None` disables failing safe: the last reading is left in place
    /// instead, for whoever would rather have stale data than loud fans.
    failsafe: Option<f64>,
    /// When a real reading last arrived. Set at startup too, so a Pico that
    /// never answers still gets the grace period before the fans go up.
    fresh: Instant,
    /// Whether the reading is currently considered lost, so that saying so is
    /// a one-off rather than a line a second.
    lost: bool,
}

impl Clock {
    fn new(failsafe: Option<f64>, now: Instant) -> Clock {
        Clock {
            failsafe,
            fresh: now,
            lost: false,
        }
    }

    /// What this round should leave published, and anything worth saying once.
    fn decide(&mut self, reading: Option<f64>, now: Instant) -> (Option<f64>, Option<String>) {
        let mut note = None;
        let value = match sane(reading) {
            Some(celsius) => {
                self.fresh = now;
                if self.lost {
                    self.lost = false;
                    note = Some(format!(
                        "coolant reading is back — publishing {celsius:.1} C"
                    ));
                }
                Some(celsius)
            }
            // Nothing this round, but recently enough that what is already
            // published is still true. A missed answer is not news.
            None if now.duration_since(self.fresh) < GRACE => None,
            None => {
                if !self.lost {
                    self.lost = true;
                    let secs = GRACE.as_secs();
                    note = Some(match self.failsafe {
                        Some(c) => format!("no coolant reading for {secs}s — publishing {c:.1} C"),
                        None => format!("no coolant reading for {secs}s — last one left standing"),
                    });
                }
                self.failsafe
            }
        };
        (value, note)
    }
}

pub struct Publisher {
    key: RegKey,
    clock: Clock,
    /// What the registry already says, so a loop sitting at 31.4 for an hour
    /// is not written three thousand times.
    written: Option<String>,
    /// The last write failure reported, so that is a one-off too.
    problem: Option<String>,
}

impl Publisher {
    /// Create the sensor and hand back something that keeps it up to date.
    ///
    /// Only the value moves afterwards; the name and unit are written once
    /// here, so the keys exist in full before HWiNFO next looks at them.
    pub fn open(failsafe: Option<f64>) -> Result<Publisher, String> {
        let path = format!(r"{CUSTOM_ROOT}\{DEVICE}\{ENTRY}");
        let (key, _) = RegKey::predef(HKEY_CURRENT_USER)
            .create_subkey(&path)
            .map_err(|err| format!(r"could not create HKCU\{path}: {err}"))?;
        for (name, value) in [("Name", SENSOR), ("Unit", "°C")] {
            key.set_value(name, &value)
                .map_err(|err| format!(r"could not write {name} under HKCU\{path}: {err}"))?;
        }
        Ok(Publisher {
            key,
            clock: Clock::new(failsafe, Instant::now()),
            written: None,
            problem: None,
        })
    }

    /// Where the sensor turns up, for the front ends to point at.
    pub fn describe() -> String {
        format!("{DEVICE}: {SENSOR}")
    }

    /// Take a round's reading — `None` if the Pico did not answer — and leave
    /// the registry saying what that round should leave it saying.
    ///
    /// `Ok(Some(..))` is a one-off note worth logging; `Err` is a write that
    /// failed, and is likewise only returned the first time it fails that way.
    pub fn publish(&mut self, reading: Option<f64>) -> Result<Option<String>, String> {
        let (value, note) = self.clock.decide(reading, Instant::now());
        if let Some(celsius) = value {
            self.write(celsius)?;
        }
        Ok(note)
    }

    /// Restart the clock, without publishing anything.
    ///
    /// A pause is the front end handing the serial port to the updater, so no
    /// reading is expected for as long as it lasts, and none of that time
    /// should count towards giving up on the Pico.
    pub fn resume(&mut self) {
        self.clock.fresh = Instant::now();
    }

    fn write(&mut self, celsius: f64) -> Result<(), String> {
        // A string is what HWiNFO expects here; it parses this every time it
        // polls. One decimal is what the display shows, and finer than a fan
        // curve can act on.
        let text = format!("{celsius:.1}");
        if self.written.as_deref() == Some(text.as_str()) {
            return Ok(());
        }
        match self.key.set_value(VALUE, &text) {
            Ok(()) => {
                self.written = Some(text);
                self.problem = None;
                Ok(())
            }
            Err(err) => {
                let problem = format!("could not update the HWiNFO custom sensor: {err}");
                if self.problem.as_deref() == Some(problem.as_str()) {
                    return Ok(()); // said once already
                }
                self.problem = Some(problem.clone());
                Err(problem)
            }
        }
    }
}

impl Drop for Publisher {
    /// Leave the failsafe behind rather than the last real reading.
    ///
    /// The keys have to stay — HWiNFO only goes looking for them when its
    /// sensors start — which means whatever is in `Value` when this process
    /// ends is what HWiNFO carries on publishing, indefinitely. A plausible
    /// number from a bridge that is no longer running is precisely what a fan
    /// curve cannot detect, so it is not what gets left there.
    fn drop(&mut self) {
        if let Some(celsius) = self.clock.failsafe {
            let _ = self.key.set_value(VALUE, &format!("{celsius:.1}"));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn at(start: Instant, secs: u64) -> Instant {
        start + Duration::from_secs(secs)
    }

    #[test]
    fn a_reading_has_to_be_a_temperature_to_be_published() {
        // The wire format says "-" for a sensor it has not got, which parses
        // to nothing at all, and a divider with an open thermistor can read
        // absurd. Neither should reach a fan curve as fact.
        assert_eq!(sane(Some(31.4)), Some(31.4));
        assert_eq!(sane(Some(-40.0)), Some(-40.0));
        assert_eq!(sane(None), None);
        assert_eq!(sane(Some(f64::NAN)), None);
        assert_eq!(sane(Some(-273.0)), None);
        assert_eq!(sane(Some(999.0)), None);
    }

    #[test]
    fn a_missed_round_leaves_the_last_reading_alone() {
        // The Pico answers between redraws, so the occasional round goes
        // unanswered. Changing what a fan curve reads over that would make
        // the radiators audibly hunt.
        let start = Instant::now();
        let mut clock = Clock::new(Some(60.0), start);

        assert_eq!(clock.decide(Some(31.4), start).0, Some(31.4));
        assert_eq!(clock.decide(None, at(start, 1)).0, None);
        assert_eq!(clock.decide(None, at(start, 20)).0, None);
    }

    #[test]
    fn a_reading_that_stays_gone_is_replaced_by_the_failsafe() {
        // The failure this exists for: a bridge that is still running but has
        // lost the Pico would otherwise leave a plausible, frozen number in
        // front of a fan curve that cannot tell.
        let start = Instant::now();
        let mut clock = Clock::new(Some(60.0), start);
        clock.decide(Some(31.4), start);

        let (value, note) = clock.decide(None, at(start, 31));
        assert_eq!(value, Some(60.0));
        assert!(
            note.is_some_and(|n| n.contains("60.0")),
            "should say so once"
        );
        // Only once, though.
        assert_eq!(clock.decide(None, at(start, 32)), (Some(60.0), None));

        let (value, note) = clock.decide(Some(32.0), at(start, 40));
        assert_eq!(value, Some(32.0));
        assert!(
            note.is_some_and(|n| n.contains("back")),
            "and once coming back"
        );
    }

    #[test]
    fn turning_the_failsafe_off_leaves_the_last_reading_standing() {
        // Stale data over loud fans, for whoever prefers it that way.
        let start = Instant::now();
        let mut clock = Clock::new(None, start);
        clock.decide(Some(31.4), start);

        let (value, note) = clock.decide(None, at(start, 31));
        assert_eq!(value, None, "nothing new is written");
        assert!(note.is_some(), "but it is still worth saying once");
    }

    #[test]
    fn a_pico_that_never_answers_still_gets_its_grace() {
        // Otherwise every login would blip the fans to full for a round,
        // between this starting and the first answer arriving.
        let start = Instant::now();
        let mut clock = Clock::new(Some(60.0), start);
        assert_eq!(clock.decide(None, start).0, None);
        assert_eq!(clock.decide(None, at(start, 31)).0, Some(60.0));
    }
}
