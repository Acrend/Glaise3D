//! The engines of the workers, started without Docker (ADR 0063): their state, and what may be
//! done to them.
//!
//! An engine is a folder of this machine that a worker runs on. The server reads what is on the
//! disk and what is under way; these functions say what that makes of the engine, whether it
//! may be installed or deleted now, and whether the NVIDIA driver can run it.

use glaise_protocol::api::{EngineProgress, EngineState};

/// The oldest major version of the NVIDIA driver that runs CUDA 12.8, which every engine on the
/// GPU targets.
pub const MINIMUM_DRIVER: u32 = 570;

/// Workers that never touch the GPU: their engine needs no driver.
pub const CPU_ONLY: [&str; 1] = ["assembly"];

/// What the server found of one engine.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Facts {
    /// The installer's mark of a complete engine is there.
    pub complete: bool,
    /// Every lock file the engine was installed from is the one of this version of Glaise3D.
    pub current: bool,
    /// The installer left the reason of a failed installation.
    pub failure: Option<String>,
    /// An installation runs now, at this step (none before its first step is known).
    pub installing: Option<Option<EngineProgress>>,
}

/// The state shown for an engine. An installation under way comes first: an engine being
/// brought up to date is complete on the disk, but its worker is stopped.
pub fn state(facts: &Facts) -> EngineState {
    if facts.installing.is_some() {
        EngineState::Installing
    } else if facts.complete && facts.current {
        EngineState::Installed
    } else if facts.complete {
        EngineState::Outdated
    } else if facts.failure.is_some() {
        EngineState::Failed
    } else {
        EngineState::Absent
    }
}

/// Why an operation on an engine is refused.
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum Refusal {
    #[error("this engine is being installed")]
    Installing,
    #[error("this engine is not installed")]
    Absent,
    #[error("the NVIDIA driver of this machine cannot run this engine")]
    Driver,
}

/// Whether the engine may be installed (or installed again) now.
pub fn may_install(state: EngineState, gpu: bool, driver_supported: bool) -> Result<(), Refusal> {
    if state == EngineState::Installing {
        return Err(Refusal::Installing);
    }
    if gpu && !driver_supported {
        return Err(Refusal::Driver);
    }
    Ok(())
}

/// Whether the engine may be deleted now. A failed engine may: what it left is removed.
pub fn may_delete(state: EngineState) -> Result<(), Refusal> {
    match state {
        EngineState::Installing => Err(Refusal::Installing),
        EngineState::Absent => Err(Refusal::Absent),
        EngineState::Installed | EngineState::Outdated | EngineState::Failed => Ok(()),
    }
}

/// The version of the NVIDIA driver, read from the text of `/proc/driver/nvidia/version`:
/// the first word that looks like `620.73.04` on the line that starts with `NVRM version`.
pub fn driver_version(text: &str) -> Option<String> {
    let line = text.lines().find(|line| line.starts_with("NVRM version"))?;
    line.split_whitespace()
        .find(|word| {
            let mut parts = word.split('.');
            parts.clone().count() >= 2
                && parts.all(|part| !part.is_empty() && part.bytes().all(|b| b.is_ascii_digit()))
        })
        .map(str::to_owned)
}

/// Whether a driver of that version runs the engines.
pub fn driver_supported(version: &str) -> bool {
    version
        .split('.')
        .next()
        .and_then(|major| major.parse::<u32>().ok())
        .is_some_and(|major| major >= MINIMUM_DRIVER)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_installation_under_way_comes_before_what_is_on_the_disk() {
        let installing =
            Facts { complete: true, current: true, installing: Some(None), ..Facts::default() };
        assert_eq!(state(&installing), EngineState::Installing);
    }

    #[test]
    fn a_complete_engine_is_installed_or_outdated_by_its_lock_files() {
        assert_eq!(
            state(&Facts { complete: true, current: true, ..Facts::default() }),
            EngineState::Installed
        );
        assert_eq!(state(&Facts { complete: true, ..Facts::default() }), EngineState::Outdated);
    }

    #[test]
    fn an_incomplete_engine_is_failed_when_a_reason_was_left_and_absent_otherwise() {
        let failed = Facts { failure: Some("no network".into()), ..Facts::default() };
        assert_eq!(state(&failed), EngineState::Failed);
        assert_eq!(state(&Facts::default()), EngineState::Absent);
    }

    #[test]
    fn one_installation_at_a_time_and_none_on_the_gpu_without_a_driver() {
        assert_eq!(may_install(EngineState::Installing, false, true), Err(Refusal::Installing));
        assert_eq!(may_install(EngineState::Absent, true, false), Err(Refusal::Driver));
        assert_eq!(may_install(EngineState::Absent, false, false), Ok(()));
        assert_eq!(may_install(EngineState::Outdated, true, true), Ok(()));
    }

    #[test]
    fn what_is_installed_or_left_by_a_failure_may_be_deleted() {
        assert_eq!(may_delete(EngineState::Installing), Err(Refusal::Installing));
        assert_eq!(may_delete(EngineState::Absent), Err(Refusal::Absent));
        for state in [EngineState::Installed, EngineState::Outdated, EngineState::Failed] {
            assert_eq!(may_delete(state), Ok(()));
        }
    }

    #[test]
    fn the_driver_version_is_read_from_both_kinds_of_kernel_module() {
        let proprietary = "NVRM version: NVIDIA UNIX x86_64 Kernel Module  550.54.14  Thu Feb 22 01:44:30 UTC 2024\nGCC version:  gcc version 12.2.0\n";
        assert_eq!(driver_version(proprietary).as_deref(), Some("550.54.14"));
        let open = "NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  620.73.04  Release Build  (dvs-builder@U22)  Mon Nov 3 2026\n";
        assert_eq!(driver_version(open).as_deref(), Some("620.73.04"));
        assert_eq!(driver_version("something else"), None);
    }

    #[test]
    fn a_driver_runs_the_engines_from_version_570_on() {
        assert!(!driver_supported("550.54.14"));
        assert!(driver_supported("570.86.10"));
        assert!(driver_supported("620.73.04"));
        assert!(!driver_supported("garbage"));
    }
}
