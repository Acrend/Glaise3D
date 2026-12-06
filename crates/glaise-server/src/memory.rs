//! Gather hardware facts and retain the detection until the user asks for a new one.

use std::sync::Mutex;

use glaise_core::memory::{Budget, Machine, budget_in_force, detected_budget};
use glaise_protocol::api::{BudgetOrigin, Hardware};
use glaise_protocol::worker::GpuReport;

use crate::workers::Entry;

pub(crate) struct Memory {
    pub chosen: Option<Budget>,
    configured: Option<Budget>,
    detected: Option<Budget>,
    seen: Option<(String, Machine)>,
    ram_total_mb: Option<u32>,
}

impl Memory {
    pub fn new(chosen: Option<Budget>, configured: Option<Budget>) -> Mutex<Self> {
        Mutex::new(Self {
            chosen,
            configured,
            detected: None,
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

    pub fn observe(&mut self, entries: &[Entry]) {
        if self.seen.is_none()
            && entries.iter().any(|entry| {
                entry
                    .status
                    .as_ref()
                    .and_then(|status| status.memory.as_ref()?.gpu.as_ref())
                    .is_some()
            })
        {
            self.detect(entries);
        }
    }

    pub fn detect(&mut self, entries: &[Entry]) {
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
        let ram = if simulated { SIMULATED_RAM } else { machine_ram() };
        let seen = Machine {
            vram_total_mb: Some(*vram_total_mb),
            vram_free_mb: *vram_free_mb,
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

#[derive(Default, Debug, PartialEq, Eq)]
struct Ram {
    total: Option<u32>,
    available: Option<u32>,
}

/// The RAM of the machine that goes with a simulated GPU, all of it available.
const SIMULATED_RAM: Ram = Ram { total: Some(SIMULATED_RAM_MB), available: Some(SIMULATED_RAM_MB) };
const SIMULATED_RAM_MB: u32 = 65_536;

fn machine_ram() -> Ram {
    std::fs::read_to_string("/proc/meminfo")
        .map_or_else(|_| Ram::default(), |text| parse_ram(&text))
}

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
        let mut memory = Memory::new(None, None).into_inner().unwrap();
        memory.observe(std::slice::from_ref(&entry));
        assert_eq!(memory.budget().unwrap().0.vram_mb, 11_264);

        let gpu = entry.status.as_mut().unwrap().memory.as_mut().unwrap().gpu.as_mut().unwrap();
        gpu.vram_free_mb = 8192;
        memory.observe(std::slice::from_ref(&entry));
        assert_eq!(memory.budget().unwrap().0.vram_mb, 11_264);
        memory.detect(&[entry]);
        assert_eq!(memory.budget().unwrap().0.vram_mb, 7168);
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
