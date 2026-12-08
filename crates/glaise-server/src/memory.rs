//! Gather hardware facts and retain the detection until the user asks for a new one.

use std::collections::BTreeMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};

use glaise_core::memory::{Budget, Machine, budget_in_force, detected_budget};
use glaise_protocol::api::{BudgetOrigin, Hardware};
use glaise_protocol::worker::GpuReport;

use crate::workers::Entry;

pub(crate) struct Memory {
    pub chosen: Option<Budget>,
    configured: Option<Budget>,
    detected: Option<Budget>,
    /// A new detection was asked for and waits for every worker to be idle.
    detect_pending: bool,
    /// Workers last seen busy, and when: a busy worker that misses a poll may still be working.
    busy: BTreeMap<String, Instant>,
    /// When a worker was last seen busy.
    last_busy: Option<Instant>,
    /// Whether the last observation had a card.
    card_reported: bool,
    seen: Option<(String, Machine)>,
    ram_total_mb: Option<u32>,
}

impl Memory {
    pub fn new(chosen: Option<Budget>, configured: Option<Budget>) -> Mutex<Self> {
        Mutex::new(Self {
            chosen,
            configured,
            detected: None,
            detect_pending: false,
            busy: BTreeMap::new(),
            last_busy: None,
            card_reported: false,
            seen: None,
            ram_total_mb: machine_ram().total,
        })
    }

    pub fn budget(&self) -> Option<(Budget, BudgetOrigin)> {
        budget_in_force(self.chosen, self.configured, self.detected)
    }

    pub fn hardware(&self) -> Option<Hardware> {
        (self.seen.is_some() || self.ram_total_mb.is_some()).then(|| Hardware {
            gpu: self.seen.as_ref().map(|(name, _)| name.clone()),
            vram_total_mb: self.seen.as_ref().and_then(|(_, machine)| machine.vram_total_mb),
            ram_total_mb: self.ram_total_mb,
        })
    }

    /// True while a card is known but its budget waits for the workers to be idle: a model job
    /// started now could not be planned, so it waits too.
    pub fn awaits_detection(&self) -> bool {
        self.card_reported && self.budget().is_none()
    }

    /// Detects the budget the first time a card is seen, or after `detect_again`, once no worker
    /// has been busy for `SETTLE`.
    ///
    /// A busy worker may be running a model it does not report: the rig and animation workers
    /// run theirs in a child process. A detection taken then would count that memory as used by
    /// another program and keep it out of the budget until the next detection. A worker that
    /// was busy and misses a poll counts as busy until it answers, or until `FORGET_BUSY`.
    pub fn observe(&mut self, entries: &[Entry], now: Instant) {
        for entry in entries {
            match &entry.status {
                Some(status) if status.busy => {
                    self.busy.insert(entry.name.clone(), now);
                }
                Some(_) => {
                    self.busy.remove(&entry.name);
                }
                None => {}
            }
        }
        self.busy.retain(|_, since| now.duration_since(*since) < FORGET_BUSY);
        if !self.busy.is_empty() {
            self.last_busy = Some(now);
        }
        self.card_reported = reports_a_card(entries);

        let due = self.seen.is_none() || self.detect_pending;
        let settled = self.last_busy.is_none_or(|last| now.duration_since(last) >= SETTLE);
        if due && settled && self.card_reported {
            self.detect(entries);
        }
    }

    /// Forgets the detection and detects again: at once when no worker has been busy lately,
    /// otherwise once they have all been idle for `SETTLE`, keeping the previous detection
    /// meanwhile.
    pub fn detect_again(&mut self, entries: &[Entry], now: Instant) {
        if reports_a_card(entries) {
            self.detect_pending = true;
            self.observe(entries, now);
        } else {
            self.detect(entries);
        }
    }

    fn detect(&mut self, entries: &[Entry]) {
        self.detect_pending = false;
        let reports = entries.iter().filter_map(|entry| entry.status.as_ref()?.memory.as_ref());
        let card = entries.iter().find_map(|entry| {
            let gpu = entry.status.as_ref()?.memory.as_ref()?.gpu.as_ref()?;
            Some((gpu, entry.manifest.as_ref().is_some_and(|manifest| manifest.simulated)))
        });
        let Some((gpu, simulated)) = card else {
            // A reset during an outage will detect again when a card answers.
            self.seen = None;
            self.detected = None;
            self.ram_total_mb = machine_ram().total;
            return;
        };
        let (vram_held_mb, ram_held_mb) = reports.fold((0u32, 0u32), |(vram, ram), report| {
            (vram.saturating_add(report.vram_used_mb), ram.saturating_add(report.ram_used_mb))
        });
        let GpuReport { name, vram_total_mb, vram_free_mb } = gpu;
        // A simulated card comes with simulated RAM: the demo must run the same on a laptop
        // and on a workstation, and its jobs allocate nothing of what their models announce.
        // Both belong to Glaise alone, so what is free is what the workers do not hold. Each
        // simulated worker reports the card as if it were alone on it, and nothing takes the
        // simulated RAM: read as reported, the detection would grow with what the workers
        // happen to hold at that moment, and a delayed detection would move the budget.
        let (vram_free_mb, ram) = if simulated {
            let available = SIMULATED_RAM_MB.saturating_sub(ram_held_mb);
            (
                vram_total_mb.saturating_sub(vram_held_mb),
                Ram { total: Some(SIMULATED_RAM_MB), available: Some(available) },
            )
        } else {
            (*vram_free_mb, machine_ram())
        };
        let seen = Machine {
            vram_total_mb: Some(*vram_total_mb),
            vram_free_mb,
            vram_held_mb,
            ram_total_mb: ram.total.unwrap_or_default(),
            ram_available_mb: ram.available.unwrap_or_default(),
            ram_held_mb,
        };
        self.seen = Some((name.clone(), seen));
        self.detected = detected_budget(seen);
        self.ram_total_mb = ram.total;
    }
}

/// How long every worker must have been idle before the card is read. Workers keep a reading
/// of the driver for two seconds, and the control plane polls them twice a second: a reading
/// taken during the last job may still be served just after it.
const SETTLE: Duration = Duration::from_secs(3);

/// How long a worker last seen busy, and unreachable since, keeps the detection waiting.
const FORGET_BUSY: Duration = Duration::from_secs(60);

fn reports_a_card(entries: &[Entry]) -> bool {
    entries.iter().any(|entry| {
        entry.status.as_ref().and_then(|status| status.memory.as_ref()?.gpu.as_ref()).is_some()
    })
}

#[derive(Default, Debug, PartialEq, Eq)]
struct Ram {
    total: Option<u32>,
    available: Option<u32>,
}

/// The RAM of the machine that goes with a simulated GPU.
const SIMULATED_RAM_MB: u32 = 65_536;

/// The RAM of this machine, from `/proc/meminfo`.
#[cfg(target_os = "linux")]
fn machine_ram() -> Ram {
    std::fs::read_to_string("/proc/meminfo")
        .map_or_else(|_| Ram::default(), |text| parse_ram(&text))
}

/// The RAM of this machine, from the `sysinfo` crate where there is no `/proc/meminfo` (on
/// Windows it calls `GlobalMemoryStatusEx`).
#[cfg(not(target_os = "linux"))]
fn machine_ram() -> Ram {
    let Ok(mut system) = sysinfo::System::new() else { return Ram::default() };
    system.refresh_memory();
    // sysinfo counts bytes, and leaves both values at 0 when it could not read them. A machine
    // has some RAM, so a total of 0 is a failed reading; 0 available may be the truth.
    let mebibytes = |bytes: u64| u32::try_from(bytes / (1024 * 1024)).unwrap_or(u32::MAX);
    match system.total_memory() {
        0 => Ram::default(),
        total => Ram {
            total: Some(mebibytes(total)),
            available: Some(mebibytes(system.available_memory())),
        },
    }
}

/// Reads the text of `/proc/meminfo`. Only Linux uses it; its tests run on every system.
#[cfg(any(target_os = "linux", test))]
fn parse_ram(text: &str) -> Ram {
    let mut ram = Ram::default();
    for line in text.lines() {
        let Some((key, value)) = line.split_once(':') else { continue };
        let target = match key {
            "MemTotal" => &mut ram.total,
            "MemAvailable" => &mut ram.available,
            _ => continue,
        };
        let mut fields = value.split_whitespace();
        let kib = fields.next().and_then(|value| value.parse::<u64>().ok());
        if fields.next() == Some("kB") {
            *target = kib.map(|kib| (kib / 1024).min(u64::from(u32::MAX)) as u32);
        }
    }
    ram
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Runs on every system CI builds for: on Windows it is the only check of the reading
    /// through `sysinfo`.
    #[test]
    fn the_ram_of_this_machine_is_read() {
        let ram = machine_ram();
        let total = ram.total.expect("the total RAM of the machine");
        let available = ram.available.expect("the available RAM of the machine");
        assert!(total > 0);
        assert!(available <= total, "{available} MiB available of {total} MiB");
    }

    #[test]
    fn the_first_observation_holds_until_a_new_detection() {
        use glaise_protocol::worker::{MemoryReport, ModelStatus, Placement, WorkerStatus};

        let mut entry = Entry {
            name: "image".into(),
            url: "http://image".into(),
            manifest: None,
            status: Some(WorkerStatus {
                name: "image".into(),
                busy: false,
                model: ModelStatus { id: None, placement: Placement::None },
                job: None,
                memory: Some(MemoryReport {
                    vram_used_mb: 0,
                    ram_used_mb: 0,
                    gpu: Some(GpuReport {
                        name: "Card".into(),
                        vram_total_mb: 16_384,
                        vram_free_mb: 12_288,
                    }),
                }),
                files: vec![],
                files_disk_mb: None,
            }),
            unreachable_since: None,
            last_used: Default::default(),
            sent_budget: None,
            sent_hugging_face: None,
            settings_refused: None,
            unavailable_since: None,
            unanswered_run: None,
        };
        let now = Instant::now();
        let mut memory = Memory::new(None, None).into_inner().unwrap();
        memory.observe(std::slice::from_ref(&entry), now);
        assert_eq!(memory.budget().unwrap().0.vram_mb, 11_264);

        let gpu = entry.status.as_mut().unwrap().memory.as_mut().unwrap().gpu.as_mut().unwrap();
        gpu.vram_free_mb = 8192;
        memory.observe(std::slice::from_ref(&entry), now);
        assert_eq!(memory.budget().unwrap().0.vram_mb, 11_264);
        memory.detect_again(&[entry], now);
        assert_eq!(memory.budget().unwrap().0.vram_mb, 7168);
    }

    /// A worker as its status shows it: busy or not, reporting 0 MiB of its own (as the rig and
    /// animation workers do, whose model lives in a child process), with or without the card.
    fn worker(name: &str, busy: bool, vram_free_mb: Option<u32>) -> Entry {
        use glaise_protocol::worker::{MemoryReport, ModelStatus, Placement, WorkerStatus};

        let gpu = vram_free_mb.map(|vram_free_mb| GpuReport {
            name: "RTX 5090".into(),
            vram_total_mb: 32_607,
            vram_free_mb,
        });
        Entry {
            name: name.into(),
            url: format!("http://{name}"),
            manifest: None,
            status: Some(WorkerStatus {
                name: name.into(),
                busy,
                model: ModelStatus { id: None, placement: Placement::None },
                job: None,
                memory: Some(MemoryReport { vram_used_mb: 0, ram_used_mb: 0, gpu }),
                files: vec![],
                files_disk_mb: None,
            }),
            unreachable_since: None,
            last_used: Default::default(),
            sent_budget: None,
            sent_hugging_face: None,
            settings_refused: None,
            unavailable_since: None,
            unanswered_run: None,
        }
    }

    fn unreachable(name: &str) -> Entry {
        Entry { status: None, unreachable_since: Some(Instant::now()), ..worker(name, false, None) }
    }

    fn vram(memory: &Memory) -> Option<u32> {
        memory.budget().map(|(budget, _)| budget.vram_mb)
    }

    #[test]
    fn the_first_detection_waits_until_the_workers_have_settled() {
        let t0 = Instant::now();
        let at = |seconds: f32| t0 + Duration::from_secs_f32(seconds);
        let mut memory = Memory::new(None, None).into_inner().unwrap();
        // A rig job holds 12 GB in its child process when the card is first seen.
        memory.observe(&[worker("image", false, Some(20_607)), worker("rig", true, None)], t0);
        assert_eq!(vram(&memory), None);
        assert!(memory.awaits_detection(), "a model job must not start unplanned");
        // The job ends, but the image worker serves its cached reading of the driver for a while.
        memory
            .observe(&[worker("image", false, Some(20_607)), worker("rig", false, None)], at(0.5));
        assert_eq!(vram(&memory), None);
        // Once settled, the whole card is free, and that is what the budget is made of.
        memory
            .observe(&[worker("image", false, Some(32_607)), worker("rig", false, None)], at(3.5));
        assert_eq!(vram(&memory), Some(31_583));
        assert!(!memory.awaits_detection());
    }

    #[test]
    fn a_busy_worker_that_misses_a_poll_still_counts_as_busy() {
        let t0 = Instant::now();
        let at = |seconds: u64| t0 + Duration::from_secs(seconds);
        let mut memory = Memory::new(None, None).into_inner().unwrap();
        memory.observe(&[worker("image", false, Some(20_607)), worker("rig", true, None)], t0);
        memory.observe(&[worker("image", false, Some(20_607)), unreachable("rig")], at(5));
        assert_eq!(vram(&memory), None);
        // It answers again, idle: the detection follows once settled.
        memory.observe(&[worker("image", false, Some(32_607)), worker("rig", false, None)], at(6));
        assert_eq!(vram(&memory), None);
        memory.observe(&[worker("image", false, Some(32_607)), worker("rig", false, None)], at(9));
        assert_eq!(vram(&memory), Some(31_583));

        // A worker that never comes back stops holding the detection after a minute.
        let mut memory = Memory::new(None, None).into_inner().unwrap();
        memory.observe(&[worker("image", false, Some(20_607)), worker("rig", true, None)], t0);
        memory.observe(&[worker("image", false, Some(30_607)), unreachable("rig")], at(30));
        assert_eq!(vram(&memory), None);
        memory.observe(&[worker("image", false, Some(30_607)), unreachable("rig")], at(61));
        assert_eq!(vram(&memory), Some(29_583));
    }

    #[test]
    fn detecting_again_during_a_job_keeps_the_previous_detection_until_it_ends() {
        let t0 = Instant::now();
        let at = |seconds: u64| t0 + Duration::from_secs(seconds);
        let mut memory = Memory::new(None, None).into_inner().unwrap();
        memory.observe(&[worker("image", false, Some(30_607))], t0);
        assert_eq!(vram(&memory), Some(29_583));

        let during = [worker("image", false, Some(20_607)), worker("rig", true, None)];
        memory.detect_again(&during, at(1));
        assert_eq!(vram(&memory), Some(29_583));
        assert!(!memory.awaits_detection(), "the previous detection still plans");
        memory.observe(&[worker("image", false, Some(32_607)), worker("rig", false, None)], at(5));
        assert_eq!(vram(&memory), Some(31_583));
        // Done: later observations do not detect again.
        memory.observe(&[worker("image", false, Some(10_000))], at(9));
        assert_eq!(vram(&memory), Some(31_583));
    }

    /// A simulated worker holding a model: it sees the card as if it were alone on it.
    fn simulated(name: &str, vram_used_mb: u32, ram_used_mb: u32) -> Entry {
        use glaise_protocol::worker::{PROTOCOL, WorkerManifest};

        let mut entry = worker(name, false, Some(32_607 - vram_used_mb));
        let report = entry.status.as_mut().unwrap().memory.as_mut().unwrap();
        report.vram_used_mb = vram_used_mb;
        report.ram_used_mb = ram_used_mb;
        entry.manifest = Some(WorkerManifest {
            protocol: PROTOCOL,
            name: name.into(),
            simulated: true,
            tasks: vec![],
            models: vec![],
        });
        entry
    }

    #[test]
    fn a_simulated_detection_does_not_depend_on_what_the_workers_hold() {
        let t0 = Instant::now();
        let mut memory = Memory::new(None, None).into_inner().unwrap();
        memory.observe(&[simulated("image", 0, 512), simulated("shape", 0, 512)], t0);
        let idle = memory.budget().unwrap().0;
        assert_eq!(idle, Budget { vram_mb: 31_583, ram_mb: 65_536 - 6553 });

        // One model on the card and another parked in RAM: the same machine, the same budget.
        let holding = [simulated("image", 12_000, 4000), simulated("shape", 0, 9000)];
        memory.detect_again(&holding, t0 + Duration::from_secs(10));
        assert_eq!(memory.budget().unwrap().0, idle);
    }

    #[test]
    fn reads_linux_memory_in_mebibytes() {
        let text = "MemTotal: 1048581 kB\nMemFree: 1 kB\nMemAvailable: 524300 kB\n";
        assert_eq!(parse_ram(text), Ram { total: Some(1024), available: Some(512) });
    }

    #[test]
    fn missing_and_malformed_fields_are_unknown() {
        assert_eq!(parse_ram("MemTotal: -2 kB\nMemAvailable: 8000 MB\n"), Ram::default());
        assert_eq!(parse_ram(""), Ram::default());
    }
}
