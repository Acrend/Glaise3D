//! The life of a job.
//!
//! ```text
//!            start            succeed
//!  queued ─────────► running ─────────► succeeded
//!    │ │                │ │ └─ fail ──► failed
//!    │ └─ fail ──► failed │ └─ cancel ► cancelled
//!    └─ cancel ► cancelled└─ interrupt ► interrupted
//! ```
//!
//! Final states never change: a job that must run again is a new job.

use glaise_protocol::api::JobState;

/// Something that happens to a job.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum JobEvent {
    /// A worker accepted the job.
    Start,
    Succeed,
    /// The worker reported an error, or refused the job before it started.
    Fail,
    /// Cancellation took effect (at once for a queued job, at a checkpoint for a running one).
    Cancel,
    /// The worker no longer knows the job: it restarted, or the control plane lost it.
    Interrupt,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
#[error("a job in state {state:?} cannot {event:?}")]
pub struct InvalidTransition {
    pub state: JobState,
    pub event: JobEvent,
}

/// The state that follows `state` when `event` happens.
pub fn transition(state: JobState, event: JobEvent) -> Result<JobState, InvalidTransition> {
    use JobEvent as E;
    use JobState as S;
    match (state, event) {
        (S::Queued, E::Start) => Ok(S::Running),
        (S::Queued | S::Running, E::Fail) => Ok(S::Failed),
        (S::Queued | S::Running, E::Cancel) => Ok(S::Cancelled),
        (S::Running, E::Succeed) => Ok(S::Succeeded),
        (S::Running, E::Interrupt) => Ok(S::Interrupted),
        _ => Err(InvalidTransition { state, event }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const STATES: [JobState; 6] = [
        JobState::Queued,
        JobState::Running,
        JobState::Succeeded,
        JobState::Failed,
        JobState::Cancelled,
        JobState::Interrupted,
    ];
    const EVENTS: [JobEvent; 5] =
        [JobEvent::Start, JobEvent::Succeed, JobEvent::Fail, JobEvent::Cancel, JobEvent::Interrupt];

    #[test]
    fn a_job_runs_then_ends() {
        let running = transition(JobState::Queued, JobEvent::Start).unwrap();
        assert_eq!(running, JobState::Running);
        assert_eq!(transition(running, JobEvent::Succeed), Ok(JobState::Succeeded));
        assert_eq!(transition(running, JobEvent::Fail), Ok(JobState::Failed));
        assert_eq!(transition(running, JobEvent::Cancel), Ok(JobState::Cancelled));
        assert_eq!(transition(running, JobEvent::Interrupt), Ok(JobState::Interrupted));
    }

    #[test]
    fn a_queued_job_can_be_cancelled_or_refused_but_not_finished() {
        assert_eq!(transition(JobState::Queued, JobEvent::Cancel), Ok(JobState::Cancelled));
        assert_eq!(transition(JobState::Queued, JobEvent::Fail), Ok(JobState::Failed));
        assert!(transition(JobState::Queued, JobEvent::Succeed).is_err());
        assert!(transition(JobState::Queued, JobEvent::Interrupt).is_err());
    }

    #[test]
    fn final_states_never_change() {
        for state in STATES.into_iter().filter(|state| state.is_final()) {
            for event in EVENTS {
                assert_eq!(transition(state, event), Err(InvalidTransition { state, event }));
            }
        }
    }

    #[test]
    fn every_transition_leaves_the_queue_or_ends_the_job() {
        for state in STATES {
            for event in EVENTS {
                if let Ok(next) = transition(state, event) {
                    assert!(next == JobState::Running || next.is_final());
                }
            }
        }
    }
}
