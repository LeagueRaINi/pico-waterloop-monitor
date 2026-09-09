//! Frame-rate metrics, from HWiNFO's PresentMon capture.
//!
//! Unlike the five sensors in `bridge`, these are not resolved once and reused
//! by index. HWiNFO publishes **one sensor per presenting process** —
//! `PresentMon [dwm.exe]`, `PresentMon [cyberpunk2077.exe]` — and which of
//! them is the one worth reporting changes while the table stays exactly the
//! same size: alt-tab from a game to a browser and both are still there, still
//! at the same indices, with the answer now different. So this rescans every
//! round. It costs a pass over the reading table and no allocation, against a
//! link that ticks once a second.
//!
//! Nothing here is opt-in. When PresentMon capture is off, or nothing is
//! rendering, every field is `None` and the display shows dashes — the same
//! thing it already does for a sensor HWiNFO does not have.

use hwinfo::Reading;

/// HWiNFO's name for one of these sensors, before the `[process.exe]` part.
const SENSOR_PREFIX: &str = "PresentMon";

/// The desktop compositor is always presenting, so it is always in the list —
/// and it is never what a frame-rate readout is about. Without this, an idle
/// machine would report the compositor's own vsync cadence as "the framerate".
const NEVER: &[&str] = &["dwm.exe"];

/// Labels to read out of the winning process's group, best first.
///
/// "Presented" over "Displayed" throughout: presented frames are what RTSS,
/// Afterburner and every in-game counter report, so this reads the same as
/// whatever else the user has on screen. Displayed is the fallback, and is
/// what `--fps` can be pointed at instead.
const FPS: &[&str] = &["Framerate Presented (avg)", "Framerate Displayed (avg)"];

/// The 1% low, not the minimum. HWiNFO's own `value_min` on these readings is
/// cumulative since it started — it is 0 from before anything was rendering,
/// and its `value_max` is some four-figure spike off a loading screen. The
/// percentiles are computed over a moving window and are the numbers a
/// benchmark would quote.
const FPS_LOW: &[&str] = &[
    "Framerate Presented (1% low)",
    "Framerate Presented (1%)",
    "Framerate Displayed (1% low)",
    "Framerate Displayed (1%)",
];

const FPS_HIGH: &[&str] = &["Framerate Presented (99%)", "Framerate Displayed (99%)"];

const FRAME_MS: &[&str] = &["Frame Time Presented (avg)", "Frame Time Displayed (avg)"];

/// Per-frame milliseconds the GPU spent actually working, and the same for the
/// CPU. These are what decide which of the two is holding the frame rate back.
const GPU_BUSY: &[&str] = &["GPU Busy (avg)", "GPU Busy"];
const CPU_BUSY: &[&str] = &["CPU Busy (avg)", "CPU Busy"];

/// Share of the frame one side has to be busy for to be called the limit.
///
/// A frame is bounded by whichever of the two is working for essentially all
/// of it. Below this on *both* counts nothing is saturated and the frame rate
/// is being held by something else — a vsync or an in-game cap — which is a
/// third answer, not a quieter version of either of the first two.
const BOUND_SHARE: f64 = 0.95;

/// Frame times below this are not a workload, they are a process presenting
/// occasionally in the background. Reporting one as the frame rate would put a
/// number on the display that belongs to nothing the user is looking at.
const MIN_FPS: f64 = 5.0;

/// What is holding the frame rate back.
#[derive(Clone, Copy, PartialEq, Eq, Default, Debug)]
pub enum Bound {
    /// Neither side is saturated: a frame cap, vsync, or nothing to draw.
    #[default]
    Neither,
    Cpu,
    Gpu,
}

impl Bound {
    /// The single character the wire protocol carries. The display spells it
    /// back out as "CPU" or "GPU" in that part's own colour, so this only has
    /// to say which of the two — and `-` for the third answer, which the
    /// display shows by simply not naming a part.
    pub fn code(self) -> &'static str {
        match self {
            Bound::Cpu => "C",
            Bound::Gpu => "G",
            Bound::Neither => "-",
        }
    }

    /// Decided from per-frame busy times rather than from utilisation
    /// percentages, which is what makes this per-*frame* rather than
    /// per-second: a GPU at 99% that finishes each frame early is not what is
    /// making frames late.
    ///
    /// One known limit, shared with every tool built on these counters:
    /// PresentMon charges the gap between frames of a *capped* application to
    /// `CPU Busy` rather than to a wait, so a vsynced 60 fps desktop app reads
    /// as CPU-limited. Nothing in the data separates that from a real CPU
    /// limit — both are "the CPU occupied the whole frame" — so this reports
    /// what the counters say. It is right where it matters, which is an
    /// application rendering as fast as it can.
    fn decide(frame_ms: Option<f64>, gpu_busy: Option<f64>, cpu_busy: Option<f64>) -> Bound {
        let Some(frame) = frame_ms.filter(|f| *f > 0.0) else {
            return Bound::Neither;
        };
        let share = |busy: Option<f64>| busy.is_some_and(|b| b / frame >= BOUND_SHARE);
        // GPU first: when both are saturated the GPU is the one that cannot be
        // helped by a faster CPU, so it is the more useful answer.
        if share(gpu_busy) {
            Bound::Gpu
        } else if share(cpu_busy) {
            Bound::Cpu
        } else {
            Bound::Neither
        }
    }
}

/// One process's frame metrics.
#[derive(Clone, Debug)]
pub struct Frames {
    /// The executable the numbers describe, e.g. `cyberpunk2077.exe`. This is
    /// for the log — the display has no room for it, and does not need it:
    /// what is rendering is whatever the user is looking at.
    pub process: String,
    pub fps: Option<f64>,
    pub fps_low: Option<f64>,
    pub fps_high: Option<f64>,
    pub frame_ms: Option<f64>,
    pub bound: Bound,
}

/// `PresentMon [name.exe]` -> `name.exe`. Anything else keeps the whole
/// sensor name, so an unexpected format shows up in the log as itself rather
/// than as an empty string.
fn process_of(sensor: &str) -> &str {
    match (sensor.find('['), sensor.rfind(']')) {
        (Some(open), Some(close)) if close > open + 1 => &sensor[open + 1..close],
        _ => sensor,
    }
}

fn is_presentmon(sensor: &str) -> bool {
    sensor.len() >= SENSOR_PREFIX.len()
        && sensor[..SENSOR_PREFIX.len()].eq_ignore_ascii_case(SENSOR_PREFIX)
}

/// First of `labels` that this group has a finite value for.
fn value(readings: &[Reading], group: &[usize], labels: &[&str]) -> Option<f64> {
    for want in labels {
        let hit = group
            .iter()
            .find(|&&i| readings[i].label.eq_ignore_ascii_case(want));
        if let Some(&i) = hit {
            if readings[i].value.is_finite() {
                return Some(readings[i].value);
            }
        }
    }
    None
}

impl Frames {
    /// The frame metrics worth showing, or `None` when nothing is rendering.
    ///
    /// `explicit` pins a process by substring (`--fps cyberpunk`), which also
    /// lifts the `NEVER` and `MIN_FPS` filters — asking for a process by name
    /// is a clear enough statement that it is wanted whatever it is doing.
    pub fn read(readings: &[Reading], explicit: Option<&str>) -> Option<Frames> {
        let mut best: Option<(f64, &str, Vec<usize>)> = None;

        let mut i = 0;
        while i < readings.len() {
            if !is_presentmon(&readings[i].sensor) {
                i += 1;
                continue;
            }
            // HWiNFO emits a sensor's readings consecutively, so one group is
            // one run over the table.
            let sensor = readings[i].sensor.as_str();
            let start = i;
            while i < readings.len() && readings[i].sensor == sensor {
                i += 1;
            }
            let group: Vec<usize> = (start..i).collect();
            let process = process_of(sensor);

            let Some(score) = Self::score(readings, &group, sensor, process, explicit) else {
                continue;
            };
            if best.as_ref().is_none_or(|(top, _, _)| score > *top) {
                best = Some((score, process, group));
            }
        }

        let (_, process, group) = best?;
        let frame_ms = value(readings, &group, FRAME_MS);
        Some(Frames {
            process: process.to_string(),
            fps: value(readings, &group, FPS),
            fps_low: value(readings, &group, FPS_LOW),
            fps_high: value(readings, &group, FPS_HIGH),
            frame_ms,
            bound: Bound::decide(
                frame_ms,
                value(readings, &group, GPU_BUSY),
                value(readings, &group, CPU_BUSY),
            ),
        })
    }

    /// How much of the GPU this process is using, in milliseconds of GPU work
    /// per second — per-frame busy time times frames per second.
    ///
    /// That, rather than frame rate alone, is what tells a game apart from the
    /// other things PresentMon is watching: a browser scrolling smoothly
    /// posts a higher frame rate than a heavy game does, and a thousandth of
    /// the GPU time.
    ///
    /// `None` means this group is not a candidate at all.
    fn score(
        readings: &[Reading],
        group: &[usize],
        sensor: &str,
        process: &str,
        explicit: Option<&str>,
    ) -> Option<f64> {
        if let Some(needle) = explicit {
            let needle = needle.to_lowercase();
            let named =
                process.to_lowercase().contains(&needle) || sensor.to_lowercase().contains(&needle);
            // A pinned process wins outright, and nothing else is eligible.
            return named.then_some(f64::INFINITY);
        }

        if NEVER.iter().any(|skip| process.eq_ignore_ascii_case(skip)) {
            return None;
        }
        let fps = value(readings, group, FPS)?;
        if fps < MIN_FPS {
            return None;
        }
        Some(value(readings, group, GPU_BUSY).unwrap_or(0.0) * fps)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hwinfo::ReadingKind;

    fn reading(sensor: &str, label: &str, value: f64, unit: &str) -> Reading {
        Reading {
            id: 0,
            sensor: sensor.to_string(),
            sensor_id: 0,
            sensor_instance: 0,
            label: label.to_string(),
            unit: unit.to_string(),
            value,
            value_min: 0.0,
            value_max: 0.0,
            value_avg: 0.0,
            kind: ReadingKind::Other(8),
        }
    }

    /// One process's worth of the readings HWiNFO actually publishes, in the
    /// order and under the labels a live instance was observed using.
    fn process(name: &str, fps: f64, gpu_busy: f64, cpu_busy: f64) -> Vec<Reading> {
        let sensor = format!("PresentMon [{name}]");
        let frame_ms = 1000.0 / fps;
        vec![
            reading(&sensor, "Framerate Presented (avg)", fps, "FPS"),
            reading(&sensor, "Framerate Presented (99%)", fps * 1.2, "FPS"),
            reading(&sensor, "Framerate Presented (1% low)", fps * 0.6, "FPS"),
            reading(&sensor, "Frame Time Presented (avg)", frame_ms, "ms"),
            reading(&sensor, "GPU Busy (avg)", gpu_busy, "ms"),
            reading(&sensor, "CPU Busy (avg)", cpu_busy, "ms"),
        ]
    }

    #[test]
    fn the_process_using_the_gpu_wins_over_the_one_with_the_higher_frame_rate() {
        // The case this exists for: a browser posts a higher frame rate than a
        // heavy game, off a rounding error's worth of GPU time.
        let mut readings = process("msedge.exe", 240.0, 0.4, 1.0);
        readings.extend(process("thegame.exe", 90.0, 10.5, 4.0));
        let frames = Frames::read(&readings, None).expect("a process should win");
        assert_eq!(frames.process, "thegame.exe");
        assert_eq!(frames.fps, Some(90.0));
    }

    #[test]
    fn the_compositor_is_never_the_answer() {
        // dwm.exe is always present, so without this an idle desktop would
        // report the compositor's vsync cadence as a frame rate.
        let readings = process("dwm.exe", 60.0, 0.4, 1.0);
        assert!(Frames::read(&readings, None).is_none());

        // ...but naming it is a clear enough statement that it is wanted.
        let frames = Frames::read(&readings, Some("dwm")).expect("pinned");
        assert_eq!(frames.process, "dwm.exe");
    }

    #[test]
    fn a_pinned_process_wins_however_little_it_is_doing() {
        let mut readings = process("thegame.exe", 90.0, 10.5, 4.0);
        readings.extend(process("obs64.exe", 30.0, 0.1, 0.2));
        let frames = Frames::read(&readings, Some("obs")).expect("pinned");
        assert_eq!(frames.process, "obs64.exe");
        // Naming one that is not there reports nothing, rather than quietly
        // falling back to whatever else happens to be rendering.
        assert!(Frames::read(&readings, Some("nothere")).is_none());
    }

    #[test]
    fn background_trickle_is_not_a_frame_rate() {
        assert!(Frames::read(&process("updater.exe", 2.0, 0.1, 0.1), None).is_none());
    }

    #[test]
    fn the_limit_is_whichever_side_is_busy_for_the_whole_frame() {
        let at = |gpu_busy, cpu_busy| {
            // 100 fps, so a frame is 10 ms and the busy figures read as a
            // percentage of it.
            Frames::read(&process("thegame.exe", 100.0, gpu_busy, cpu_busy), None)
                .unwrap()
                .bound
        };
        assert_eq!(at(9.9, 3.0), Bound::Gpu);
        assert_eq!(at(3.0, 9.9), Bound::Cpu);
        // Capped: neither side is saturated, and saying "CPU" because it is
        // the larger of two small numbers would be inventing a bottleneck.
        assert_eq!(at(3.0, 4.0), Bound::Neither);
        // Both saturated is reported as GPU — the one a faster CPU cannot fix.
        assert_eq!(at(9.9, 9.9), Bound::Gpu);
    }

    #[test]
    fn a_table_with_no_presentmon_sensors_reports_nothing() {
        let readings = vec![reading(
            "CPU [#0]: AMD Ryzen 7 7700X",
            "CPU (Tctl/Tdie)",
            64.5,
            "°C",
        )];
        assert!(Frames::read(&readings, None).is_none());
    }

    #[test]
    fn the_process_name_comes_out_of_the_sensor_name() {
        assert_eq!(process_of("PresentMon [dwm.exe]"), "dwm.exe");
        // Nothing to unwrap: keep the whole name rather than reporting "".
        assert_eq!(process_of("PresentMon"), "PresentMon");
        assert_eq!(process_of("PresentMon []"), "PresentMon []");
    }
}
