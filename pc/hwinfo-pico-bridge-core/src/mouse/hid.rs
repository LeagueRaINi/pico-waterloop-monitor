//! What a mouse protocol needs from a HID device, and where devices come
//! from.
//!
//! Both are traits so that everything above them — every protocol, and the
//! polling in `super` — runs in tests against a device that is a few lines of
//! Rust, which is the only way most of the catalogue will ever be run at all.
//!
//! `Hid` carries feature reports and nothing else, because that is all the
//! one protocol here uses. A family that talks in input and output reports
//! adds those methods when it arrives.

use hidapi::{HidApi, HidDevice};
use std::time::Duration;

/// The device stopped being there: unplugged, or refusing I/O outright.
/// Distinct from a device that is present and has nothing to say.
#[derive(Debug)]
pub(crate) struct Lost;

/// One open HID collection.
///
/// Reports are passed as hidapi passes them: the report id in byte 0 — zero
/// for a device whose reports are unnumbered — and the data after it.
pub(crate) trait Hid {
    fn vendor_id(&self) -> u16;
    fn product_id(&self) -> u16;
    fn send_feature(&self, report: &[u8]) -> Result<(), Lost>;
    /// Fails unless `report` is exactly the size of the collection's feature
    /// report, which is what makes asking for one a way to recognise it.
    fn get_feature(&self, report: &mut [u8]) -> Result<(), Lost>;
    /// Give the device this long to act on what it was just sent.
    fn settle(&self, time: Duration) {
        std::thread::sleep(time);
    }
}

pub(crate) trait Bus {
    /// Every collection that will open, of every device `wanted` says yes to
    /// by vendor and product id.
    ///
    /// The collections Windows keeps for itself — the mouse and keyboard
    /// proper — do not open and are simply not in the answer.
    fn scan(&mut self, wanted: &dyn Fn(u16, u16) -> bool) -> Vec<Box<dyn Hid>>;
}

/// The machine's real HID devices.
pub(crate) struct System {
    api: HidApi,
}

impl System {
    pub(crate) fn new() -> Result<System, String> {
        // Nothing is enumerated up front; `scan` does that when asked.
        HidApi::disable_device_discovery();
        HidApi::new()
            .map(|api| System { api })
            .map_err(|err| format!("could not start HID access: {err}"))
    }
}

impl Bus for System {
    fn scan(&mut self, wanted: &dyn Fn(u16, u16) -> bool) -> Vec<Box<dyn Hid>> {
        if self.api.reset_devices().is_err() || self.api.add_devices(0, 0).is_err() {
            return Vec::new();
        }
        self.api
            .device_list()
            .filter(|info| wanted(info.vendor_id(), info.product_id()))
            .filter_map(|info| {
                let device = info.open_device(&self.api).ok()?;
                Some(Box::new(Collection {
                    device,
                    vendor_id: info.vendor_id(),
                    product_id: info.product_id(),
                }) as Box<dyn Hid>)
            })
            .collect()
    }
}

struct Collection {
    device: HidDevice,
    vendor_id: u16,
    product_id: u16,
}

impl Hid for Collection {
    fn vendor_id(&self) -> u16 {
        self.vendor_id
    }

    fn product_id(&self) -> u16 {
        self.product_id
    }

    fn send_feature(&self, report: &[u8]) -> Result<(), Lost> {
        self.device.send_feature_report(report).map_err(|_| Lost)
    }

    fn get_feature(&self, report: &mut [u8]) -> Result<(), Lost> {
        self.device
            .get_feature_report(report)
            .map(|_| ())
            .map_err(|_| Lost)
    }
}

#[cfg(test)]
pub(crate) mod fake {
    use super::{Hid, Lost};
    use std::cell::RefCell;
    use std::rc::Rc;
    use std::time::Duration;

    /// Every report a fake was sent, for the test that made it to look at.
    pub(crate) type Sent = Rc<RefCell<Vec<Vec<u8>>>>;

    /// A device that is a function: from the feature report it is sent, to
    /// the one it shows afterwards. `None` is the device having gone.
    ///
    /// This is the whole of what a protocol family's tests need, so that
    /// none of them has to build a mouse of its own.
    pub(crate) struct Scripted<F> {
        ids: (u16, u16),
        respond: F,
        showing: RefCell<Vec<u8>>,
        sent: Sent,
    }

    impl<F: Fn(&[u8]) -> Option<Vec<u8>> + 'static> Scripted<F> {
        /// `feature_len` counts the report id; zero is a collection with no
        /// feature report at all.
        pub(crate) fn device(
            vendor_id: u16,
            product_id: u16,
            feature_len: usize,
            respond: F,
        ) -> (Box<dyn Hid>, Sent) {
            let sent = Sent::default();
            let hid = Scripted {
                ids: (vendor_id, product_id),
                respond,
                showing: RefCell::new(vec![0; feature_len]),
                sent: Rc::clone(&sent),
            };
            (Box::new(hid), sent)
        }
    }

    /// One of a device's other collections: it opens, has no feature report
    /// to give, and fails the test if anything is written to it.
    pub(crate) fn deaf(vendor_id: u16, product_id: u16) -> Box<dyn Hid> {
        let respond = |report: &[u8]| -> Option<Vec<u8>> {
            panic!("an unrecognised collection was written to: {report:02x?}")
        };
        Scripted::device(vendor_id, product_id, 0, respond).0
    }

    impl<F: Fn(&[u8]) -> Option<Vec<u8>>> Hid for Scripted<F> {
        fn vendor_id(&self) -> u16 {
            self.ids.0
        }

        fn product_id(&self) -> u16 {
            self.ids.1
        }

        fn send_feature(&self, report: &[u8]) -> Result<(), Lost> {
            self.sent.borrow_mut().push(report.to_vec());
            *self.showing.borrow_mut() = (self.respond)(report).ok_or(Lost)?;
            Ok(())
        }

        fn get_feature(&self, report: &mut [u8]) -> Result<(), Lost> {
            let showing = self.showing.borrow();
            if showing.is_empty() || report.len() != showing.len() {
                return Err(Lost);
            }
            report.copy_from_slice(&showing);
            Ok(())
        }

        fn settle(&self, _time: Duration) {}
    }
}
