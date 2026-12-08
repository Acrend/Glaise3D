//! When a worker process that stopped is started again.
//!
//! The control plane can start its workers as processes of its own. A worker that stops while
//! the application runs is started again, on three rules:
//!
//! 1. **Wait longer each time.** The first restart comes after a second, each one after it waits
//!    twice as long, up to half a minute: a worker that cannot start does not spin the machine.
//! 2. **Give up after a few quick failures in a row.** A worker that keeps dying just after its
//!    start will not be cured by one more try. It stays stopped, the interface shows it as
//!    unreachable, and its log says why.
//! 3. **Forget old failures.** A worker that ran for a minute had started well: when it stops
//!    after that, the count starts again from one.

use std::time::Duration;

/// The numbers of the rule.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Policy {
    /// Wait before the first restart; doubled for each failure that follows.
    pub first_delay: Duration,
    /// No wait is longer than this.
    pub longest_delay: Duration,
    /// A worker that ran at least this long had started well: earlier failures are forgotten.
    pub settled_after: Duration,
    /// How many failures in a row are followed by a restart. The next one is the last.
    pub restarts: u32,
}

impl Default for Policy {
    /// Restarts after 1, 2, 4, 8 and 16 seconds, then gives up: about half a minute of trying.
    fn default() -> Self {
        Self {
            first_delay: Duration::from_secs(1),
            longest_delay: Duration::from_secs(30),
            settled_after: Duration::from_secs(60),
            restarts: 5,
        }
    }
}

/// What to do with a worker that stopped.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Next {
    /// Start it again once `after` has passed. `failures` is the count to give back to
    /// [`after_exit`] if it stops again.
    Restart { after: Duration, failures: u32 },
    /// Leave it stopped.
    GiveUp,
}

/// Decides what follows the end of a worker process that nobody asked to stop.
///
/// `failures` is the count the previous decision returned (zero for a worker that never
/// stopped), `ran_for` how long the process lived. A process that could not be started at all
/// counts as one that lived for no time.
pub fn after_exit(policy: &Policy, failures: u32, ran_for: Duration) -> Next {
    let failures = if ran_for >= policy.settled_after { 1 } else { failures.saturating_add(1) };
    if failures > policy.restarts {
        return Next::GiveUp;
    }
    // Doubling overflows after a few dozen failures: past that, the longest wait is the answer.
    let doubled = 2_u32
        .checked_pow(failures - 1)
        .and_then(|factor| policy.first_delay.checked_mul(factor))
        .unwrap_or(policy.longest_delay);
    Next::Restart { after: doubled.min(policy.longest_delay), failures }
}

#[cfg(test)]
mod tests {
    use super::*;

    const QUICK: Duration = Duration::from_millis(200);

    fn seconds(count: u64) -> Duration {
        Duration::from_secs(count)
    }

    /// Lets a worker die at once again and again, and lists the waits until the rule gives up.
    fn waits_until_given_up(policy: &Policy) -> Vec<Duration> {
        let mut waits = Vec::new();
        let mut failures = 0;
        while let Next::Restart { after, failures: counted } = after_exit(policy, failures, QUICK) {
            waits.push(after);
            failures = counted;
            assert!(waits.len() < 1000, "the rule never gives up");
        }
        waits
    }

    #[test]
    fn the_first_restart_comes_after_the_first_delay() {
        let next = after_exit(&Policy::default(), 0, QUICK);
        assert_eq!(next, Next::Restart { after: seconds(1), failures: 1 });
    }

    #[test]
    fn each_quick_failure_doubles_the_wait_then_the_rule_gives_up() {
        let waits = waits_until_given_up(&Policy::default());
        assert_eq!(waits, [1, 2, 4, 8, 16].map(seconds));
    }

    #[test]
    fn no_wait_is_longer_than_the_longest_delay() {
        let policy = Policy { restarts: 8, ..Policy::default() };
        let waits = waits_until_given_up(&policy);
        assert_eq!(waits, [1, 2, 4, 8, 16, 30, 30, 30].map(seconds));
    }

    #[test]
    fn a_worker_that_had_settled_starts_the_count_again() {
        let policy = Policy::default();
        // Four quick failures, then a run of two minutes: the next wait is the first one again.
        let next = after_exit(&policy, 4, seconds(120));
        assert_eq!(next, Next::Restart { after: seconds(1), failures: 1 });
        // Exactly the settling time counts as settled.
        let next = after_exit(&policy, 5, policy.settled_after);
        assert_eq!(next, Next::Restart { after: seconds(1), failures: 1 });
    }

    #[test]
    fn a_worker_that_was_given_up_stays_given_up() {
        let policy = Policy::default();
        assert_eq!(after_exit(&policy, policy.restarts, QUICK), Next::GiveUp);
        assert_eq!(after_exit(&policy, u32::MAX, QUICK), Next::GiveUp);
    }

    #[test]
    fn a_policy_without_restarts_gives_up_at_once() {
        let policy = Policy { restarts: 0, ..Policy::default() };
        assert_eq!(after_exit(&policy, 0, QUICK), Next::GiveUp);
        // Even a worker that ran for long: no restart was allowed at all.
        assert_eq!(after_exit(&policy, 0, seconds(3600)), Next::GiveUp);
    }

    #[test]
    fn a_huge_count_of_restarts_does_not_overflow() {
        let policy = Policy { restarts: u32::MAX, ..Policy::default() };
        let next = after_exit(&policy, 4_000_000, QUICK);
        assert_eq!(next, Next::Restart { after: seconds(30), failures: 4_000_001 });
    }
}
