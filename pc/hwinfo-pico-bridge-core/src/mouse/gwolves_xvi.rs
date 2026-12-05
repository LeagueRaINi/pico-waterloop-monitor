//! G-Wolves' "XVI" generation: the HSK Pro and its receivers.
//!
//! The wire format is the one the OpenMouse project documents
//! (<https://github.com/OpenMouse-Project/mouse-protocol>, its
//! `docs/gwolves-devices.md` and XVI driver), decoded there from G-Wolves' own
//! web driver. The device takes unnumbered 64-byte feature reports in one of
//! two layouts:
//!
//! ```text
//! frame:   [0, 0, 2, length, class, command, data...]
//! legacy:  [0, length, command, wireless, data...]
//! ```
//!
//! and its reply mirrors the request, with a status in byte 0 and the command
//! echoed where it was sent. A command with its top bit set is a read; the
//! same command without it is the write. Only reads are sent — see the rules
//! in `super` — and a test here holds every request to that.

use super::hid::{Hid, Lost};
use super::{Model, Protocol, Reading, Session};
use std::time::Duration;

const VENDOR: u16 = 0x33e4;

const fn model(product_id: u16, name: &'static str, wired: bool, verified: bool) -> Model {
    Model {
        vendor_id: VENDOR,
        product_id,
        name,
        wired,
        verified,
    }
}

/// G-Wolves lists many more models on this protocol than are here. Each is a
/// row away, and is added when someone has one to run it against, or at
/// least wants it: an unverified row is a mouse this has never met.
const MODELS: &[Model] = &[
    model(0x5807, "G-Wolves HSK Pro (4K receiver)", false, true),
    model(0x5817, "G-Wolves HSK Pro (8K receiver)", false, false),
    model(0x5808, "G-Wolves HSK Pro (wired)", true, false),
];

const PACKET: usize = 64;
type Packet = [u8; PACKET];
/// A packet as hidapi passes it, behind the report id these reports lack.
type Report = [u8; PACKET + 1];

/// The frame layout's addressee: the mouse, as opposed to its receiver.
const TO_MOUSE: u8 = 2;
/// The only profile G-Wolves' own driver ever addresses.
const PROFILE: u8 = 1;
const MAX_STAGES: u8 = 7;

const STATUS_DONE: u8 = 0xa1;
/// The receiver answering alone, the request echoed back unchanged: its mouse
/// is asleep, switched off or out of range.
const STATUS_RECEIVER_ONLY: u8 = 0xa0;
const STATUS_ASLEEP: u8 = 2;

/// How long a reply is waited for, in looks at the feature report this far
/// apart. An awake mouse has answered by the first; the wait is spent on the
/// sampling loop's own thread, so it is kept well short of a round.
const REPLY_EVERY: Duration = Duration::from_millis(20);
const REPLY_LOOKS: u32 = 12;

/// Sanity bounds on a DPI stage, wider than any sensor these mice carry.
const DPI_RANGE: std::ops::RangeInclusive<u32> = 50..=99_950;

fn frame(length: u8, class: u8, command: u8, data: &[u8]) -> Packet {
    let mut packet = [0u8; PACKET];
    packet[2..6].copy_from_slice(&[TO_MOUSE, length, class, command]);
    packet[6..6 + data.len()].copy_from_slice(data);
    packet
}

fn legacy(length: u8, command: u8, wireless: bool) -> Packet {
    let mut packet = [0u8; PACKET];
    packet[1..4].copy_from_slice(&[length, command, u8::from(wireless)]);
    packet
}

fn battery_request(wireless: bool) -> Packet {
    legacy(2, 0x8f, wireless)
}

fn polling_request(wireless: bool) -> Packet {
    legacy(2, 0x82, wireless)
}

fn dpi_stages_request() -> Packet {
    frame(10, 1, 0x81, &[PROFILE, MAX_STAGES])
}

fn active_stage_request() -> Packet {
    frame(2, 1, 0x82, &[PROFILE])
}

/// Where a request carries its command, and so where its reply echoes it. A
/// frame keeps byte 1 zero; a legacy request has its length there.
fn command_at(request: &Packet) -> usize {
    if request[1] == 0 {
        5
    } else {
        2
    }
}

#[derive(Debug, PartialEq, Eq)]
enum Answer {
    /// The mouse answered; the reply carries what was asked for.
    Done,
    /// Nobody to ask: asleep, off, out of range, or refusing.
    Nobody,
    /// What is in the report is not the answer to this request yet.
    NotYet,
}

fn classify(request: &Packet, reply: &[u8]) -> Answer {
    let at = command_at(request);
    if reply.len() < PACKET || reply[at] != request[at] {
        return Answer::NotYet;
    }
    // A frame's reply also carries its addressee and class where they were
    // sent. Without those, a legacy reply still in the report could pass for
    // a frame's on the strength of one data byte happening to match.
    if at == 5 && (reply[2] != request[2] || reply[4] != request[4]) {
        return Answer::NotYet;
    }
    match reply[0] {
        STATUS_DONE => Answer::Done,
        STATUS_RECEIVER_ONLY | STATUS_ASLEEP => Answer::Nobody,
        status if status > STATUS_DONE => Answer::Nobody,
        _ => Answer::NotYet,
    }
}

/// The polling rate, from the code the mouse keeps for it. Over the cable the
/// 4 kHz code reads back and means 1 kHz, as it does on G-Wolves' own page.
fn parse_polling(reply: &Packet, wireless: bool) -> Option<u32> {
    match reply[4] {
        8 => Some(125),
        4 => Some(250),
        2 => Some(500),
        1 => Some(1000),
        32 => Some(2000),
        64 if wireless => Some(4000),
        64 => Some(1000),
        128 => Some(8000),
        _ => None,
    }
}

/// `(percent, charging)`. A percentage over 100 is the mouse saying it does
/// not know, which is not a level.
fn parse_battery(reply: &Packet) -> Option<(u8, bool)> {
    (reply[5] <= 100).then_some((reply[5], reply[4] == 1))
}

/// The DPI of the stage in use, out of the stage table and the reply naming
/// which stage that is. Stages are `[x, y]` big-endian word pairs from byte
/// 8; the X axis is the one reported, as it is on G-Wolves' own page.
fn parse_dpi(stages: &Packet, active: &Packet) -> Option<u32> {
    let count = stages[7].min(MAX_STAGES);
    let stage = active[7];
    if stage == 0 || stage > count {
        return None;
    }
    let at = 8 + usize::from(stage - 1) * 4;
    let dpi = u32::from(u16::from_be_bytes([stages[at], stages[at + 1]]));
    DPI_RANGE.contains(&dpi).then_some(dpi)
}

pub(crate) struct Xvi;

impl Protocol for Xvi {
    fn models(&self) -> &'static [Model] {
        MODELS
    }

    /// A receiver is several HID collections — a keyboard for its macros, a
    /// few vendor-defined ones — and the protocol is on whichever has a
    /// 64-byte feature report. Asking for that report is how it is told
    /// apart: a read, which every other collection refuses.
    fn open(&self, hid: Box<dyn Hid>, model: &'static Model) -> Option<Box<dyn Session>> {
        let mut probe: Report = [0; PACKET + 1];
        hid.get_feature(&mut probe).ok()?;
        Some(Box::new(XviSession {
            hid,
            wireless: !model.wired,
        }))
    }
}

struct XviSession {
    hid: Box<dyn Hid>,
    /// Goes into every legacy request: whether this is a receiver speaking
    /// for the mouse, or the mouse itself on its cable.
    wireless: bool,
}

impl XviSession {
    /// Send one request and wait for its answer. `Ok(None)` is nobody
    /// answering.
    fn ask(&self, request: &Packet) -> Result<Option<Packet>, Lost> {
        let mut report: Report = [0; PACKET + 1];
        report[1..].copy_from_slice(request);
        self.hid.send_feature(&report)?;
        for _ in 0..REPLY_LOOKS {
            self.hid.settle(REPLY_EVERY);
            let mut report: Report = [0; PACKET + 1];
            self.hid.get_feature(&mut report)?;
            let mut reply: Packet = [0; PACKET];
            reply.copy_from_slice(&report[1..]);
            match classify(request, &reply) {
                Answer::Done => return Ok(Some(reply)),
                Answer::Nobody => return Ok(None),
                Answer::NotYet => {}
            }
        }
        Ok(None)
    }
}

impl Session for XviSession {
    fn read(&mut self) -> Result<Option<Reading>, Lost> {
        // Battery first: it is the cheapest way to find out that nobody is
        // there, and with nobody there the rest is not worth asking.
        let Some(battery) = self.ask(&battery_request(self.wireless))? else {
            return Ok(None);
        };
        let battery = parse_battery(&battery);
        let polling_hz = self
            .ask(&polling_request(self.wireless))?
            .and_then(|polling| parse_polling(&polling, self.wireless));
        let dpi = match self.ask(&dpi_stages_request())? {
            Some(stages) => self
                .ask(&active_stage_request())?
                .and_then(|active| parse_dpi(&stages, &active)),
            None => None,
        };
        Ok(Some(Reading {
            dpi,
            polling_hz,
            battery: battery.map(|(percent, _)| percent),
            charging: battery.is_some_and(|(_, charging)| charging),
        }))
    }
}

#[cfg(test)]
mod tests {
    use super::super::hid::fake::Scripted;
    use super::*;

    /// An HSK Pro behind its 4K receiver: 76%, 4 kHz, four stages, the second
    /// in use.
    fn awake(report: &[u8]) -> Option<Vec<u8>> {
        let mut reply = report.to_vec();
        reply[1] = STATUS_DONE;
        match (report[2], report[3], report[6]) {
            (2, 0x8f, _) => reply[5..7].copy_from_slice(&[0, 76]),
            (2, 0x82, _) => reply[5] = 64,
            (0, _, 0x81) => reply[8..17].copy_from_slice(&[4, 1, 144, 1, 144, 3, 32, 3, 32]),
            (0, _, 0x82) => reply[8] = 2,
            _ => panic!("not a request this protocol should send: {report:02x?}"),
        }
        Some(reply)
    }

    fn asleep(report: &[u8]) -> Option<Vec<u8>> {
        let mut reply = report.to_vec();
        reply[1] = STATUS_RECEIVER_ONLY;
        Some(reply)
    }

    #[test]
    fn a_read_is_four_requests_and_none_of_them_a_write() {
        let (hid, sent) = Scripted::device(VENDOR, 0x5807, PACKET + 1, awake);
        let mut session = Xvi.open(hid, &MODELS[0]).expect("its own collection");
        assert_eq!(
            session.read().unwrap(),
            Some(Reading {
                dpi: Some(800),
                polling_hz: Some(4000),
                battery: Some(76),
                charging: false,
            })
        );

        // As the wire has them, report id first: battery, polling rate, the
        // stage table, the stage in use.
        let sent = sent.borrow();
        let heads: Vec<&[u8]> = sent.iter().map(|report| &report[..9]).collect();
        assert_eq!(
            heads,
            [
                [0, 0, 2, 0x8f, 1, 0, 0, 0, 0],
                [0, 0, 2, 0x82, 1, 0, 0, 0, 0],
                [0, 0, 0, 2, 10, 1, 0x81, 1, 7],
                [0, 0, 0, 2, 2, 1, 0x82, 1, 0],
            ]
        );
        // A command is a write, and the same command with its top bit set is
        // the read of it.
        for report in sent.iter() {
            let request: Packet = report[1..].try_into().unwrap();
            assert_ne!(request[command_at(&request)] & 0x80, 0);
        }
    }

    #[test]
    fn a_sleeping_mouse_is_nobody_rather_than_a_flat_battery() {
        // The receiver answers alone: the request echoed with 0xa0 and no
        // data. Read as an answer, those zeroes would be 0%.
        let (hid, sent) = Scripted::device(VENDOR, 0x5807, PACKET + 1, asleep);
        let mut session = Xvi.open(hid, &MODELS[0]).unwrap();
        assert_eq!(session.read().unwrap(), None);
        assert_eq!(sent.borrow().len(), 1, "and it is not asked the rest");
    }

    #[test]
    fn what_is_left_in_the_report_is_not_the_answer() {
        // The report goes on showing the last reply until the mouse has
        // answered this one, however finished that reply looks.
        let mut stale = battery_request(true);
        stale[0] = STATUS_DONE;
        assert_eq!(classify(&dpi_stages_request(), &stale), Answer::NotYet);
        assert_eq!(classify(&battery_request(true), &stale), Answer::Done);

        // And a stage the table does not have is not a DPI.
        let mut stages = dpi_stages_request();
        stages[7..10].copy_from_slice(&[1, 3, 32]);
        let mut active = active_stage_request();
        active[7] = 1;
        assert_eq!(parse_dpi(&stages, &active), Some(800));
        active[7] = 2;
        assert_eq!(parse_dpi(&stages, &active), None);
    }
}
