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

use glaise_protocol::api::BudgetOrigin;
use glaise_protocol::common::{MemoryNeed, TimestampMs};
use glaise_protocol::worker::{ModelDescriptor, ParamNeed, Placement};
use serde_json::Value;

/// Memory the application may use, in mebibytes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Budget {
    pub vram_mb: u32,
    pub ram_mb: u32,
}

impl From<MemoryNeed> for Budget {
    fn from(need: MemoryNeed) -> Self {
        Self { vram_mb: need.vram_mb, ram_mb: need.ram_mb }
    }
}

impl From<Budget> for MemoryNeed {
    fn from(budget: Budget) -> Self {
        Self { vram_mb: budget.vram_mb, ram_mb: budget.ram_mb }
    }
}

/// A snapshot of memory available to the application, in mebibytes.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Machine {
    /// Absent until a worker reports a card.
    pub vram_total_mb: Option<u32>,
    pub vram_free_mb: u32,
    pub vram_held_mb: u32,
    pub ram_total_mb: u32,
    pub ram_available_mb: u32,
    pub ram_held_mb: u32,
}

/// Reserves space for the system and counts memory our own workers can release.
pub fn detected_budget(seen: Machine) -> Option<Budget> {
    let vram_total = seen.vram_total_mb?;
    let ram_reserve = (seen.ram_total_mb / 10).max(4096);
    let usable = |free: u32, held: u32, reserve: u32, total: u32| {
        (u64::from(free) + u64::from(held)).saturating_sub(u64::from(reserve)).min(u64::from(total))
            as u32
    };
    Some(Budget {
        vram_mb: usable(seen.vram_free_mb, seen.vram_held_mb, 1024, vram_total),
        ram_mb: usable(seen.ram_available_mb, seen.ram_held_mb, ram_reserve, seen.ram_total_mb),
    })
}

/// The first available budget in order of precedence, with its source.
pub fn budget_in_force(
    chosen: Option<Budget>,
    configured: Option<Budget>,
    detected: Option<Budget>,
) -> Option<(Budget, BudgetOrigin)> {
    [
        (chosen, BudgetOrigin::Chosen),
        (configured, BudgetOrigin::Configured),
        (detected, BudgetOrigin::Detected),
    ]
    .into_iter()
    .find_map(|(budget, origin)| budget.map(|budget| (budget, origin)))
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

/// The full and reduced needs of a job of `model` with these parameters.
///
/// A model may declare figures that hold from some value of a parameter up, such as a larger
/// grid. Every entry whose parameter reaches its threshold applies, and the job is planned with
/// the largest of their figures: planning a job with a figure measured on lighter jobs starts it
/// under a budget it cannot run in. A reduced mode remains only when every applying entry has
/// one. With no entry applying, the model's own figures hold.
pub fn job_need(model: &ModelDescriptor, params: &Value) -> (MemoryNeed, Option<MemoryNeed>) {
    let applies = |entry: &&ParamNeed| {
        params
            .get(&entry.param)
            .and_then(Value::as_f64)
            .is_some_and(|value| value >= entry.at_least)
    };
    let mut applying = model.needs.iter().filter(applies).peekable();
    if applying.peek().is_none() {
        return (model.memory, model.reduced_memory);
    }
    let larger = |a: MemoryNeed, b: MemoryNeed| MemoryNeed {
        vram_mb: a.vram_mb.max(b.vram_mb),
        ram_mb: a.ram_mb.max(b.ram_mb),
    };
    let none = MemoryNeed { vram_mb: 0, ram_mb: 0 };
    let mut full = none;
    let mut reduced = Some(none);
    for entry in applying {
        full = larger(full, entry.memory);
        reduced = reduced.zip(entry.reduced_memory).map(|(a, b)| larger(a, b));
    }
    (full, reduced)
}

/// The parameters a job's memory is planned from: its own, with the defaults of the task's
/// schema for those it leaves out, since the worker runs with them.
///
/// A value outside the `enum` its schema lists is left out instead: the worker refuses it, and
/// that refusal must not be reported as a lack of memory.
pub fn planned_params(params: &Value, schema: &Value) -> Value {
    let mut planned = params.clone();
    let (Some(fields), Some(properties)) =
        (planned.as_object_mut(), schema["properties"].as_object())
    else {
        return planned;
    };
    for (name, property) in properties {
        match fields.get(name) {
            Some(value) => {
                let allowed =
                    property["enum"].as_array().is_none_or(|values| values.contains(value));
                if !allowed {
                    fields.remove(name);
                }
            }
            None => {
                if let Some(default) = property.get("default") {
                    fields.insert(name.clone(), default.clone());
                }
            }
        }
    }
    planned
}

/// Select the peak to plan for, preferring the full model when it fits alone.
pub fn working_need(
    full: MemoryNeed,
    reduced: Option<MemoryNeed>,
    budget: Budget,
) -> Result<MemoryNeed, DoesNotFit> {
    let fits = |need: MemoryNeed| need.vram_mb <= budget.vram_mb && need.ram_mb <= budget.ram_mb;
    if fits(full) {
        return Ok(full);
    }
    let need = reduced.unwrap_or(full);
    if fits(need) { Ok(need) } else { Err(DoesNotFit { need, budget }) }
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
    working_need(need, None, budget)?;

    let mut holders: Vec<Holder> = others.to_vec();
    holders.sort_by_key(|holder| holder.last_used);

    // VRAM first: park idle models, least recently used first, until the new one fits.
    for index in 0..holders.len() {
        if total(&holders, Holder::vram_mb) <= u64::from(budget.vram_mb - need.vram_mb) {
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
            if total(&holders, Holder::ram_mb) <= u64::from(budget.ram_mb - need.ram_mb) {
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

fn total(holders: &[Holder], amount: fn(&Holder) -> u32) -> u64 {
    holders.iter().map(|holder| u64::from(amount(holder))).sum()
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
    fn detection_counts_releasable_memory_and_reserves_space() {
        let seen = Machine {
            vram_total_mb: Some(16 * GB),
            vram_free_mb: 10 * GB,
            vram_held_mb: 3 * GB,
            ram_total_mb: 80 * GB,
            ram_available_mb: 36 * GB,
            ram_held_mb: 12 * GB,
        };
        assert_eq!(detected_budget(seen), Some(budget(12, 40)));
        assert_eq!(detected_budget(Machine::default()), None);
        let empty = Machine { vram_total_mb: Some(512), ram_total_mb: 1024, ..Machine::default() };
        assert_eq!(detected_budget(empty), Some(budget(0, 0)));
        let capped = Machine { vram_held_mb: u32::MAX, ram_held_mb: u32::MAX, ..seen };
        assert_eq!(detected_budget(capped), Some(budget(16, 80)));
        let small = Machine { ram_total_mb: 32 * GB, ram_available_mb: 20 * GB, ..seen };
        assert_eq!(detected_budget(small), Some(budget(12, 28)));
    }

    #[test]
    fn chosen_then_configured_then_detected() {
        let (chosen, configured, detected) = (budget(1, 2), budget(3, 4), budget(5, 6));
        assert_eq!(
            budget_in_force(Some(chosen), Some(configured), Some(detected)),
            Some((chosen, BudgetOrigin::Chosen))
        );
        assert_eq!(
            budget_in_force(None, Some(configured), Some(detected)),
            Some((configured, BudgetOrigin::Configured))
        );
        assert_eq!(
            budget_in_force(None, None, Some(detected)),
            Some((detected, BudgetOrigin::Detected))
        );
        assert_eq!(budget_in_force(None, None, None), None);
    }

    #[test]
    fn planning_prefers_full_then_reduced_and_reports_the_smallest_failure() {
        let (full, reduced, limit) = (need(12, 24), need(8, 24), budget(10, 32));
        assert_eq!(working_need(full, Some(reduced), budget(16, 32)), Ok(full));
        assert_eq!(working_need(full, Some(reduced), limit), Ok(reduced));
        let others = [holder("judge", Placement::Gpu, 2, 4, 4)];
        assert_eq!(
            make_room(working_need(full, Some(reduced), limit).unwrap(), &others, limit),
            Ok(vec![])
        );
        let too_small = budget(6, 32);
        assert_eq!(
            working_need(full, Some(reduced), too_small),
            Err(DoesNotFit { need: reduced, budget: too_small })
        );
        assert_eq!(working_need(full, None, limit), Err(DoesNotFit { need: full, budget: limit }));
    }

    /// TRELLIS.2 4B as its worker declares it: the reduced figure holds up to a 1024 grid.
    fn trellis() -> ModelDescriptor {
        serde_json::from_value(serde_json::json!({
            "id": "trellis-2-4b",
            "title": "TRELLIS.2 4B",
            "licence": { "name": "MIT", "commercial_use": "allowed" },
            "memory": { "vram_mb": 15_500, "ram_mb": 37_500 },
            "parked_ram_mb": 20_000,
            "reduced_memory": { "vram_mb": 5_800, "ram_mb": 37_500 },
            "needs": [{
                "param": "resolution",
                "at_least": 1536,
                "memory": { "vram_mb": 15_500, "ram_mb": 37_500 },
                "reduced_memory": { "vram_mb": 9_400, "ram_mb": 37_500 }
            }]
        }))
        .unwrap()
    }

    fn mb(vram_mb: u32, ram_mb: u32) -> MemoryNeed {
        MemoryNeed { vram_mb, ram_mb }
    }

    #[test]
    fn a_job_is_planned_with_the_figures_of_its_parameters() {
        let model = trellis();
        let own = (mb(15_500, 37_500), Some(mb(5_800, 37_500)));
        assert_eq!(job_need(&model, &serde_json::json!({})), own);
        assert_eq!(job_need(&model, &serde_json::json!({ "resolution": 1024 })), own);
        assert_eq!(job_need(&model, &serde_json::json!({ "resolution": "1536" })), own);
        assert_eq!(
            job_need(&model, &serde_json::json!({ "resolution": 1536 })),
            (mb(15_500, 37_500), Some(mb(9_400, 37_500)))
        );
    }

    #[test]
    fn a_default_of_the_schema_is_planned_and_a_value_it_refuses_is_not() {
        let schema = serde_json::json!({ "properties": {
            "resolution": { "type": "integer", "enum": [512, 1024, 1536], "default": 1536 },
            "seed": { "type": "integer" }
        }});
        let model = trellis();
        let at_1536 = job_need(&model, &serde_json::json!({ "resolution": 1536 }));
        let omitted = planned_params(&serde_json::json!({ "seed": 3 }), &schema);
        assert_eq!(omitted, serde_json::json!({ "seed": 3, "resolution": 1536 }));
        assert_eq!(job_need(&model, &omitted), at_1536);
        let explicit = planned_params(&serde_json::json!({ "resolution": 1024 }), &schema);
        assert_eq!(explicit, serde_json::json!({ "resolution": 1024 }));
        let invalid = planned_params(&serde_json::json!({ "resolution": 2048 }), &schema);
        assert_eq!(invalid, serde_json::json!({}));
        assert_eq!(job_need(&model, &invalid), (model.memory, model.reduced_memory));
    }

    #[test]
    fn the_largest_figures_of_the_applying_entries_win_and_a_reduced_mode_needs_them_all() {
        let mut model = trellis();
        model.needs.push(ParamNeed {
            param: "faces".into(),
            at_least: 1_000_000.0,
            memory: mb(16_000, 30_000),
            reduced_memory: None,
        });
        let params = serde_json::json!({ "resolution": 1536, "faces": 2_000_000 });
        assert_eq!(job_need(&model, &params), (mb(16_000, 37_500), None));
    }

    #[test]
    fn a_1536_grid_is_refused_under_a_budget_it_cannot_run_in() {
        // `task test:gpu:tiers`, tier 6700 MiB: the job was started on the 5800 MiB figure,
        // then died out of memory, as the worker's own measurement (9364 MiB) said it would.
        let budget = Budget { vram_mb: 6_700, ram_mb: 104_484 };
        let (full, reduced) = job_need(&trellis(), &serde_json::json!({ "resolution": 1536 }));
        let refused = working_need(full, reduced, budget);
        assert_eq!(refused, Err(DoesNotFit { need: mb(9_400, 37_500), budget }));
        let (full, reduced) = job_need(&trellis(), &serde_json::json!({ "resolution": 1024 }));
        assert_eq!(working_need(full, reduced, budget), Ok(mb(5_800, 37_500)));
    }

    #[test]
    fn a_resident_judge_is_parked_before_a_1536_grid() {
        // Planned at 5800 MiB, the job left a 5000 MiB judge on the card: 14364 MiB > 12000.
        let budget = Budget { vram_mb: 12_000, ram_mb: 104_484 };
        let judge = Holder {
            worker: "judge".into(),
            placement: Placement::Gpu,
            memory: mb(5_000, 2_000),
            parked_ram_mb: 0,
            last_used: TimestampMs(1),
        };
        let (full, reduced) = job_need(&trellis(), &serde_json::json!({ "resolution": 1536 }));
        let need = working_need(full, reduced, budget).unwrap();
        assert_eq!(make_room(need, &[judge], budget), Ok(vec![Action::Park("judge".into())]));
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
        assert!(
            total(&after, Holder::vram_mb) + u64::from(need.vram_mb) <= u64::from(budget.vram_mb)
        );
        assert!(total(&after, Holder::ram_mb) + u64::from(need.ram_mb) <= u64::from(budget.ram_mb));
    }
}
