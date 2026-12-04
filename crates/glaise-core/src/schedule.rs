//! Which waiting jobs may start now.
//!
//! Two rules, both inherited from the prototype:
//!
//! 1. **One GPU job at a time, in arrival order.** Models do not fit in VRAM together, so GPU
//!    jobs take turns, and a later job never overtakes an earlier one.
//! 2. **CPU jobs do not wait behind the GPU.** A download or a thumbnail starts as soon as its
//!    worker is free.
//!
//! A worker runs one job at a time, whatever the lane.

use std::collections::HashSet;

use glaise_protocol::common::Lane;

/// A job that is waiting or running, reduced to what scheduling needs.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Slot<'a> {
    pub job: &'a str,
    pub worker: &'a str,
    pub lane: Lane,
}

/// The jobs of `waiting` (oldest first) that may start while `running` are in progress.
pub fn next_to_start<'a>(waiting: &[Slot<'a>], running: &[Slot<'_>]) -> Vec<&'a str> {
    let mut busy_workers: HashSet<&str> = running.iter().map(|slot| slot.worker).collect();
    // Closed while a GPU job runs, and as soon as the oldest waiting GPU job has been looked at:
    // whether it starts or has to wait for its worker, nothing behind it may overtake it.
    let mut gpu_lane_closed = running.iter().any(|slot| slot.lane == Lane::Gpu);
    let mut starting = Vec::new();

    for slot in waiting {
        let worker_free = !busy_workers.contains(slot.worker);
        let may_start = match slot.lane {
            Lane::Cpu => worker_free,
            Lane::Gpu => {
                let first_in_line = !gpu_lane_closed;
                gpu_lane_closed = true;
                first_in_line && worker_free
            }
        };
        if may_start {
            busy_workers.insert(slot.worker);
            starting.push(slot.job);
        }
    }
    starting
}

#[cfg(test)]
mod tests {
    use super::*;

    fn gpu<'a>(job: &'a str, worker: &'a str) -> Slot<'a> {
        Slot { job, worker, lane: Lane::Gpu }
    }

    fn cpu<'a>(job: &'a str, worker: &'a str) -> Slot<'a> {
        Slot { job, worker, lane: Lane::Cpu }
    }

    #[test]
    fn nothing_waiting_starts_nothing() {
        assert!(next_to_start(&[], &[gpu("a", "image")]).is_empty());
    }

    #[test]
    fn only_the_oldest_gpu_job_starts() {
        let waiting = [gpu("a", "image"), gpu("b", "shape"), gpu("c", "image")];
        assert_eq!(next_to_start(&waiting, &[]), ["a"]);
    }

    #[test]
    fn gpu_jobs_wait_while_one_runs_even_on_another_worker() {
        let waiting = [gpu("b", "shape")];
        assert!(next_to_start(&waiting, &[gpu("a", "image")]).is_empty());
    }

    #[test]
    fn cpu_jobs_start_beside_a_running_gpu_job() {
        let waiting = [gpu("b", "shape"), cpu("c", "export")];
        assert_eq!(next_to_start(&waiting, &[gpu("a", "image")]), ["c"]);
    }

    #[test]
    fn a_worker_runs_one_job_at_a_time_whatever_the_lane() {
        let waiting = [cpu("b", "shape"), cpu("c", "shape"), cpu("d", "export")];
        assert_eq!(next_to_start(&waiting, &[]), ["b", "d"]);
        assert_eq!(next_to_start(&waiting, &[gpu("a", "shape")]), ["d"]);
    }

    #[test]
    fn a_gpu_job_waiting_for_its_worker_is_not_overtaken() {
        // "a" is first in the GPU line but its worker is busy with a CPU job.
        let waiting = [gpu("a", "shape"), gpu("b", "image")];
        assert!(next_to_start(&waiting, &[cpu("x", "shape")]).is_empty());
    }
}
