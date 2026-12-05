//! The mouse's DPI and battery level, for the display's bottom row.
//!
//! Neither is something HWiNFO has, and neither is something Windows has
//! either: a 2.4 GHz receiver is not a Bluetooth device with a battery
//! service, and no standard anywhere says what a DPI setting is. Both live
//! behind each vendor's own HID protocol, so there is no generic way to ask —
//! only a catalogue of mice and the protocols they speak.
//!
//! That catalogue is built to be long. There are a few hundred gaming mice
//! and a few dozen protocols between them, so the two are kept apart:
//!
//! - **A protocol family is one file** next to this one, implementing
//!   [`Protocol`]: how to recognise the HID collection that carries it, and
//!   how to read a [`Reading`] out of it. It is listed once, in `PROTOCOLS`.
//! - **A mouse is one row** in its family's `MODELS` table: USB ids, a name,
//!   whether it is the cable or a receiver, and whether anyone has actually
//!   run it. Adding a mouse on a known protocol touches nothing else.
//!
//! Everything here is polling, pacing and bookkeeping that no family should
//! have to repeat. It is tested once, below, against a made-up protocol, and
//! two rules every family has to keep are checked there for all of them at
//! once:
//!
//! - **Read only.** This watches a mouse somebody is using. Nothing may be
//!   sent that changes a setting, and a collection that has not been
//!   recognised as the protocol's is never written to at all.
//! - **Nobody is not zero.** A sleeping mouse, or a receiver answering on its
//!   own, is `Ok(None)` — not a reading of 0% — and a device that has gone is
//!   `Err`.
//!
//! Which leaves a family's own tests with only what is its own: the requests
//! as its wire has them, one read decoded, and its way of saying nobody is
//! there — a handful, on the scripted device in `hid::fake`, and not a mouse
//! simulator per vendor.

mod gwolves_xvi;
mod hid;

use hid::{Bus, Lost, System};
use std::time::{Duration, Instant};

/// What a mouse says about itself. A family fills in what its protocol has.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Reading {
    pub dpi: Option<u32>,
    pub polling_hz: Option<u32>,
    /// Percent.
    pub battery: Option<u8>,
    pub charging: bool,
}

/// One catalogued device: a USB id, and what is known about it.
pub(crate) struct Model {
    pub(crate) vendor_id: u16,
    pub(crate) product_id: u16,
    /// As the log names it, which is the only place it is shown.
    pub(crate) name: &'static str,
    /// The mouse itself on its cable, rather than a receiver speaking for
    /// it. With both plugged in the mouse is on the cable and its receiver
    /// has nobody to speak for, so cables are tried first.
    pub(crate) wired: bool,
    /// Whether this has been run against the real thing. The rest are here
    /// on the strength of the vendor's own configuration saying they speak
    /// the same protocol, and the log says so when one turns up.
    pub(crate) verified: bool,
}

/// One protocol family.
pub(crate) trait Protocol: Sync {
    fn models(&self) -> &'static [Model];

    /// Take this collection of one of `models`, if it is the one that
    /// carries the protocol. A device is several collections and at most one
    /// of them is; the rest are handed here too, and must be declined
    /// without being written to.
    fn open(&self, hid: Box<dyn hid::Hid>, model: &'static Model) -> Option<Box<dyn Session>>;
}

/// A recognised collection, ready to be asked.
pub(crate) trait Session {
    /// `Ok(None)`: the device is there and nobody is answering — the mouse
    /// is asleep, off or out of range. `Err`: the device is not there.
    fn read(&mut self) -> Result<Option<Reading>, Lost>;
}

type Catalogue = &'static [&'static dyn Protocol];

const PROTOCOLS: Catalogue = &[&gwolves_xvi::Xvi];

fn catalogued(
    catalogue: Catalogue,
    vendor_id: u16,
    product_id: u16,
) -> Option<(&'static dyn Protocol, &'static Model)> {
    catalogue.iter().find_map(|protocol| {
        protocol
            .models()
            .iter()
            .find(|model| model.vendor_id == vendor_id && model.product_id == product_id)
            .map(|model| (*protocol, model))
    })
}

/// How often the mouse is asked. Battery moves over hours; DPI moves when the
/// button under the mouse is pressed, and this is how long the display takes
/// to notice.
const POLL_EVERY: Duration = Duration::from_secs(5);

/// How long a reading stands without being renewed. Long enough to ride out
/// a poll or two that went unanswered; short enough that a mouse that has
/// gone to sleep is not reported as though it were still being watched.
const HOLD: Duration = Duration::from_secs(16);

struct Link {
    session: Box<dyn Session>,
    model: &'static Model,
}

struct Poller<B: Bus> {
    bus: B,
    catalogue: Catalogue,
    link: Option<Link>,
    reading: Option<Reading>,
    /// When `reading` was last renewed.
    read_at: Instant,
    next_poll: Instant,
    /// The model last reported to the log, so that a mouse waking up every
    /// few minutes is not news every time.
    announced: Option<&'static str>,
    /// Whether finding nothing has been said yet.
    missing_said: bool,
}

impl<B: Bus> Poller<B> {
    fn new(bus: B, catalogue: Catalogue, now: Instant) -> Poller<B> {
        Poller {
            bus,
            catalogue,
            link: None,
            reading: None,
            read_at: now,
            next_poll: now,
            announced: None,
            missing_said: false,
        }
    }

    /// The first catalogued mouse that answers, cables before receivers.
    ///
    /// Answering is the test, rather than being plugged in: a receiver is
    /// there whether or not its mouse is, and two mice on one machine are
    /// told apart by which of them is awake.
    fn connect(&mut self) -> Option<(Link, Reading)> {
        let catalogue = self.catalogue;
        let mut found: Vec<_> = self
            .bus
            .scan(&|vendor_id, product_id| catalogued(catalogue, vendor_id, product_id).is_some())
            .into_iter()
            .filter_map(|hid| {
                let (protocol, model) = catalogued(catalogue, hid.vendor_id(), hid.product_id())?;
                Some((protocol, model, hid))
            })
            .collect();
        found.sort_by_key(|(_, model, _)| !model.wired);
        for (protocol, model, hid) in found {
            let Some(mut session) = protocol.open(hid, model) else {
                continue;
            };
            if let Ok(Some(reading)) = session.read() {
                return Some((Link { session, model }, reading));
            }
        }
        None
    }

    /// The current reading, asking the mouse again if it is time to, and
    /// anything worth logging once.
    ///
    /// A device is not held on to past a poll that got nothing. Whatever the
    /// reason — asleep, unplugged, moved from its receiver to its cable —
    /// looking again from scratch next time is right for all of them.
    fn poll(&mut self, now: Instant) -> (Option<Reading>, Option<String>) {
        let mut note = None;
        if now >= self.next_poll {
            self.next_poll = now + POLL_EVERY;
            let held = self.link.as_mut().map(|link| link.session.read());
            let fresh = match held {
                Some(Ok(Some(reading))) => Some(reading),
                Some(_) => {
                    self.link = None;
                    None
                }
                None => self.connect().map(|(link, reading)| {
                    self.link = Some(link);
                    reading
                }),
            };
            match (fresh, &self.link) {
                (Some(reading), Some(link)) => {
                    self.reading = Some(reading);
                    self.read_at = now;
                    if self.announced != Some(link.model.name) {
                        self.announced = Some(link.model.name);
                        let untested = if link.model.verified {
                            ""
                        } else {
                            " — an untested model"
                        };
                        note = Some(format!("mouse: {}{untested}", link.model.name));
                    }
                }
                _ if self.announced.is_none() && !self.missing_said => {
                    self.missing_said = true;
                    note = Some("no supported mouse is answering yet; still looking".to_string());
                }
                _ => {}
            }
        }
        if now.duration_since(self.read_at) > HOLD {
            self.reading = None;
        }
        (self.reading, note)
    }
}

/// Polls whichever catalogued mouse is plugged in and awake.
pub struct Mouse(Poller<System>);

impl Mouse {
    pub fn new() -> Result<Mouse, String> {
        Ok(Mouse(Poller::new(
            System::new()?,
            PROTOCOLS,
            Instant::now(),
        )))
    }

    /// The current reading, if there is one, and anything worth logging once.
    /// Cheap to call every round: the mouse is only asked every few seconds.
    pub fn poll(&mut self, now: Instant) -> (Option<Reading>, Option<String>) {
        self.0.poll(now)
    }
}

#[cfg(test)]
mod tests {
    use super::hid::fake::{deaf, Scripted};
    use super::hid::Hid;
    use super::*;
    use std::cell::{Cell, RefCell};
    use std::collections::HashSet;
    use std::rc::Rc;

    /// A protocol of one byte, so that what is tested here is the polling
    /// and not any vendor: asked anything, the device shows its battery
    /// level, and zero is nobody answering.
    struct Stub;
    const STUB: Catalogue = &[&Stub];

    const RECEIVER: u16 = 1;
    const CABLE: u16 = 2;
    const STUB_MODELS: &[Model] = &[
        Model {
            vendor_id: 0,
            product_id: RECEIVER,
            name: "Stub (receiver)",
            wired: false,
            verified: true,
        },
        Model {
            vendor_id: 0,
            product_id: CABLE,
            name: "Stub (wired)",
            wired: true,
            verified: false,
        },
    ];

    impl Protocol for Stub {
        fn models(&self) -> &'static [Model] {
            STUB_MODELS
        }

        fn open(&self, hid: Box<dyn Hid>, _: &'static Model) -> Option<Box<dyn Session>> {
            hid.get_feature(&mut [0; 2]).ok()?;
            Some(Box::new(StubSession(hid)))
        }
    }

    struct StubSession(Box<dyn Hid>);

    impl Session for StubSession {
        fn read(&mut self) -> Result<Option<Reading>, Lost> {
            let mut report = [0; 2];
            self.0.send_feature(&report)?;
            self.0.get_feature(&mut report)?;
            Ok((report[1] != 0).then_some(Reading {
                dpi: None,
                polling_hz: None,
                battery: Some(report[1]),
                charging: false,
            }))
        }
    }

    /// What is plugged in, as `(product id, battery)`, and how often it was
    /// looked for.
    #[derive(Default)]
    struct Desk {
        plugged: RefCell<Vec<(u16, Rc<Cell<u8>>)>>,
        scans: Cell<u32>,
    }

    struct FakeBus(Rc<Desk>);

    impl Bus for FakeBus {
        fn scan(&mut self, wanted: &dyn Fn(u16, u16) -> bool) -> Vec<Box<dyn Hid>> {
            self.0.scans.set(self.0.scans.get() + 1);
            let mut found = Vec::new();
            for (product_id, battery) in self.0.plugged.borrow().iter() {
                if !wanted(0, *product_id) {
                    continue;
                }
                // Every device brings a collection that is not the
                // protocol's, ahead of the one that is.
                found.push(deaf(0, *product_id));
                let battery = Rc::clone(battery);
                found.push(
                    Scripted::device(0, *product_id, 2, move |_| Some(vec![0, battery.get()])).0,
                );
            }
            found
        }
    }

    fn desk(plugged: &[(u16, u8)]) -> (Rc<Desk>, Poller<FakeBus>, Instant) {
        let desk = Rc::new(Desk::default());
        for (product_id, battery) in plugged {
            let battery = Rc::new(Cell::new(*battery));
            desk.plugged.borrow_mut().push((*product_id, battery));
        }
        let start = Instant::now();
        let poller = Poller::new(FakeBus(Rc::clone(&desk)), STUB, start);
        (desk, poller, start)
    }

    fn battery(desk: &Desk, product_id: u16) -> Rc<Cell<u8>> {
        let plugged = desk.plugged.borrow();
        let (_, battery) = plugged.iter().find(|(id, _)| *id == product_id).unwrap();
        Rc::clone(battery)
    }

    fn level(polled: (Option<Reading>, Option<String>)) -> Option<u8> {
        polled.0.and_then(|reading| reading.battery)
    }

    fn secs(start: Instant, secs: u64) -> Instant {
        start + Duration::from_secs(secs)
    }

    #[test]
    fn the_catalogue_names_every_device_once() {
        // With a few hundred rows across a few dozen files, the same USB id
        // in two of them is the mistake waiting to happen — and which of the
        // two protocols would then be spoken to that mouse is an accident.
        let mut seen = HashSet::new();
        for model in PROTOCOLS.iter().flat_map(|protocol| protocol.models()) {
            assert!(!model.name.is_empty());
            assert!(
                seen.insert((model.vendor_id, model.product_id)),
                "{:04x}:{:04x} ({}) is catalogued twice",
                model.vendor_id,
                model.product_id,
                model.name
            );
        }
    }

    #[test]
    fn no_protocol_writes_to_a_collection_it_has_not_recognised() {
        // Every family is handed the wrong collections of its own devices
        // before the right one. The fake fails the test if it is sent a byte.
        for protocol in PROTOCOLS {
            for model in protocol.models() {
                let other = deaf(model.vendor_id, model.product_id);
                assert!(protocol.open(other, model).is_none(), "{}", model.name);
            }
        }
    }

    #[test]
    fn a_mouse_is_found_announced_once_and_asked_every_few_seconds() {
        let (desk, mut poller, start) = desk(&[(RECEIVER, 76)]);
        let (reading, note) = poller.poll(start);
        assert_eq!(reading.and_then(|r| r.battery), Some(76));
        assert_eq!(note.as_deref(), Some("mouse: Stub (receiver)"));

        // Called every round, asked every few seconds — and once found,
        // asked without being looked for again.
        battery(&desk, RECEIVER).set(75);
        assert_eq!(poller.poll(secs(start, 1)), (reading, None));
        assert_eq!(level(poller.poll(secs(start, 5))), Some(75));
        assert_eq!(desk.scans.get(), 1);
    }

    #[test]
    fn a_mouse_that_falls_asleep_is_dropped_after_a_while_and_comes_back() {
        let (desk, mut poller, start) = desk(&[(RECEIVER, 76)]);
        poller.poll(start);

        battery(&desk, RECEIVER).set(0);
        // A poll or two unanswered is not worth blanking the row over, but
        // it is not reported indefinitely as though it were being watched.
        assert_eq!(level(poller.poll(secs(start, 5))), Some(76));
        assert_eq!(level(poller.poll(secs(start, 15))), Some(76));
        assert_eq!(poller.poll(secs(start, 20)), (None, None));

        battery(&desk, RECEIVER).set(74);
        let (reading, note) = poller.poll(secs(start, 25));
        assert_eq!(reading.and_then(|r| r.battery), Some(74));
        assert_eq!(note, None, "waking up is not news");
    }

    #[test]
    fn the_cable_is_asked_before_the_receiver() {
        // Plugged in to charge, the mouse is on the cable — and nobody has
        // run this model, which the log owns up to.
        let (_desk, mut poller, start) = desk(&[(RECEIVER, 60), (CABLE, 40)]);
        let (reading, note) = poller.poll(start);
        assert_eq!(reading.and_then(|r| r.battery), Some(40));
        assert_eq!(
            note.as_deref(),
            Some("mouse: Stub (wired) — an untested model")
        );
    }

    #[test]
    fn nothing_answering_is_said_once() {
        let (desk, mut poller, start) = desk(&[(RECEIVER, 0)]);
        let (reading, note) = poller.poll(start);
        assert_eq!(reading, None);
        assert!(note.is_some_and(|note| note.contains("still looking")));
        assert_eq!(poller.poll(secs(start, 5)), (None, None));
        assert_eq!(desk.scans.get(), 2, "and it is looked for again");
    }
}
