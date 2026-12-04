//! Which models must leave before another one works.
//!
//! The models of the chain do not fit in memory together. Before a worker gets a job, the
//! control plane makes room for its model:
//!
//! - an idle model on the GPU is **parked** in RAM when RAM allows it, so that it comes back in
//!   seconds;
//! - it is **unloaded** when RAM is short, which is what lets a small machine run at all.
//!
//! The least recently used model leaves first. Figures come from each worker's manifest (measured
//! peaks), never from constants in this code.

use glaise_protocol::common::{MemoryNeed, TimestampMs};
use glaise_protocol::worker::Placement;

/// Memory the application may use, in mebibytes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Budget {
    pub vram_mb: u32,
    pub ram_mb: u32,
}

/// A model held by a worker other than the one about to work.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Holder {
    pub worker: String,
    pub placement: Placement,
    /// What the model occupies while on the GPU.
    pub memory: MemoryNeed,
    /// What it occupies once parked.
    pub parked_ram_mb: u32,
    pub last_used: TimestampMs,
}

impl Holder {
    fn vram_mb(&self) -> u32 {
        if self.placement == Placement::Gpu { self.memory.vram_mb } else { 0 }
    }

    fn ram_mb(&self) -> u32 {
        match self.placement {
            Placement::Gpu => self.memory.ram_mb,
            Placement::Ram => self.parked_ram_mb,
            Placement::None => 0,
        }
    }
}

/// An order to send to a worker, by name.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Action {
    Park(String),
    Unload(String),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
#[error(
    "the model needs {} MB of VRAM and {} MB of RAM, the budget is {} MB and {} MB",
    need.vram_mb, need.ram_mb, budget.vram_mb, budget.ram_mb
)]
pub struct DoesNotFit {
    pub need: MemoryNeed,
    pub budget: Budget,
}

/// The orders that make room for a model needing `need`, given what the `others` hold.
///
/// Returns no order when everything already fits, and an error when the model would not fit
/// even alone: the caller reports that instead of starting a job that is bound to fail.
pub fn make_room(
    need: MemoryNeed,
    others: &[Holder],
    budget: Budget,
) -> Result<Vec<Action>, DoesNotFit> {
    if need.vram_mb > budget.vram_mb || need.ram_mb > budget.ram_mb {
        return Err(DoesNotFit { need, budget });
    }

    let mut holders: Vec<Holder> = others.to_vec();
    holders.sort_by_key(|holder| holder.last_used);

    // VRAM first: park idle models, least recently used first, until the new one fits.
    for index in 0..holders.len() {
        if total(&holders, Holder::vram_mb) + need.vram_mb <= budget.vram_mb {
            break;
        }
        if holders[index].placement == Placement::Gpu {
            holders[index].placement = Placement::Ram;
        }
    }

    // Then RAM: unload what is parked (including what was just parked), then what is still on
    // the GPU, least recently used first.
    for parked_first in [Placement::Ram, Placement::Gpu] {
        for index in 0..holders.len() {
            if total(&holders, Holder::ram_mb) + need.ram_mb <= budget.ram_mb {
                break;
            }
            if holders[index].placement == parked_first {
                holders[index].placement = Placement::None;
            }
        }
    }

    // Compare with where each model was: one order per model that moved.
    let before = |worker: &str| others.iter().find(|holder| holder.worker == worker);
    Ok(holders
        .iter()
        .filter_map(|after| {
            let was = before(&after.worker)?.placement;
            match after.placement {
                now if now == was => None,
                Placement::Ram => Some(Action::Park(after.worker.clone())),
                Placement::None => Some(Action::Unload(after.worker.clone())),
                Placement::Gpu => None,
            }
        })
        .collect())
}

fn total(holders: &[Holder], amount: fn(&Holder) -> u32) -> u32 {
    holders.iter().map(amount).sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    const GB: u32 = 1024;

    fn holder(
        worker: &str,
        placement: Placement,
        vram_gb: u32,
        ram_gb: u32,
        parked_gb: u32,
    ) -> Holder {
        Holder {
            worker: worker.to_string(),
            placement,
            memory: MemoryNeed { vram_mb: vram_gb * GB, ram_mb: ram_gb * GB },
            parked_ram_mb: parked_gb * GB,
            last_used: TimestampMs::default(),
        }
    }

    fn need(vram_gb: u32, ram_gb: u32) -> MemoryNeed {
        MemoryNeed { vram_mb: vram_gb * GB, ram_mb: ram_gb * GB }
    }

    fn budget(vram_gb: u32, ram_gb: u32) -> Budget {
        Budget { vram_mb: vram_gb * GB, ram_mb: ram_gb * GB }
    }

    #[test]
    fn nothing_moves_when_everything_fits() {
        let others = [holder("image", Placement::Gpu, 12, 40, 20)];
        assert_eq!(make_room(need(11, 24), &others, budget(32, 96)), Ok(vec![]));
    }

    #[test]
    fn an_idle_model_is_parked_when_vram_is_short_and_ram_allows() {
        let others = [holder("image", Placement::Gpu, 12, 40, 20)];
        let orders = make_room(need(11, 24), &others, budget(16, 64)).unwrap();
        assert_eq!(orders, [Action::Park("image".into())]);
    }

    #[test]
    fn it_is_unloaded_instead_when_ram_is_short() {
        let others = [holder("image", Placement::Gpu, 12, 40, 20)];
        let orders = make_room(need(11, 24), &others, budget(16, 32)).unwrap();
        assert_eq!(orders, [Action::Unload("image".into())]);
    }

    #[test]
    fn the_least_recently_used_model_leaves_first() {
        let mut old = holder("judge", Placement::Gpu, 10, 10, 8);
        let mut recent = holder("image", Placement::Gpu, 10, 10, 8);
        old.last_used = TimestampMs(100);
        recent.last_used = TimestampMs(200);
        let orders = make_room(need(10, 10), &[recent, old], budget(24, 96)).unwrap();
        assert_eq!(orders, [Action::Park("judge".into())]);
    }

    #[test]
    fn parked_models_are_unloaded_before_models_on_the_gpu() {
        let others = [
            holder("image", Placement::Gpu, 8, 20, 10),
            holder("judge", Placement::Ram, 20, 25, 20),
        ];
        // VRAM fits (8 + 8 <= 24); RAM does not (20 + 20 + 30 > 64) until the parked judge leaves.
        let orders = make_room(need(8, 30), &others, budget(24, 64)).unwrap();
        assert_eq!(orders, [Action::Unload("judge".into())]);
    }

    #[test]
    fn a_model_already_out_of_memory_gets_no_order() {
        let others = [holder("image", Placement::None, 12, 40, 20)];
        assert_eq!(make_room(need(11, 24), &others, budget(12, 32)), Ok(vec![]));
    }

    #[test]
    fn a_model_larger_than_the_budget_is_refused() {
        let refused = make_room(need(20, 24), &[], budget(16, 64));
        assert_eq!(refused, Err(DoesNotFit { need: need(20, 24), budget: budget(16, 64) }));
        let message = refused.unwrap_err().to_string();
        assert!(message.contains("20480 MB of VRAM"), "{message}");
    }

    #[test]
    fn the_plan_always_fits_the_budget() {
        let others = [
            holder("image", Placement::Gpu, 12, 40, 20),
            holder("judge", Placement::Gpu, 20, 25, 20),
            holder("rig", Placement::Ram, 16, 26, 12),
        ];
        let (need, budget) = (need(11, 24), budget(24, 48));
        let orders = make_room(need, &others, budget).unwrap();

        let mut after = others.to_vec();
        for order in &orders {
            let (worker, placement) = match order {
                Action::Park(worker) => (worker, Placement::Ram),
                Action::Unload(worker) => (worker, Placement::None),
            };
            after.iter_mut().find(|holder| &holder.worker == worker).unwrap().placement = placement;
        }
        assert!(total(&after, Holder::vram_mb) + need.vram_mb <= budget.vram_mb);
        assert!(total(&after, Holder::ram_mb) + need.ram_mb <= budget.ram_mb);
    }
}
