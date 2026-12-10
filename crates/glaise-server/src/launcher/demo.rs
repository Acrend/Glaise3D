//! The demo profile: the six simulated workers, run by the `glaise-mock-worker` found beside
//! the executable of the control plane, each on a local port picked when the plan is made.

use std::ffi::OsString;
use std::net::{Ipv4Addr, SocketAddr, TcpListener};
use std::path::{Path, PathBuf};

use anyhow::{Context, bail};

use super::{Plan, WorkerProcess};
use crate::config::WorkerAddress;

/// One simulated worker per role of the application, as `compose.yaml` runs them.
pub(super) const ROLES: [&str; 6] = ["image", "shape", "judge", "rig", "animation", "assembly"];

/// File name of the simulated worker, without the `.exe` of Windows.
const MOCK_WORKER: &str = "glaise-mock-worker";

pub fn plan(data_dir: &Path) -> anyhow::Result<Plan> {
    let program = beside_this_executable(MOCK_WORKER)?;
    // The workers share the data directory with the control plane; an absolute path reads the
    // same from any process.
    let data_dir = std::path::absolute(data_dir)
        .with_context(|| format!("cannot resolve the data directory {}", data_dir.display()))?;
    let ports = free_local_ports(ROLES.len()).context("cannot find free local ports")?;
    Ok(workers(&program, &data_dir, &ports))
}

/// The plan itself: worker number `n` of [`ROLES`] listens on port number `n` of `ports`.
fn workers(program: &Path, data_dir: &Path, ports: &[u16]) -> Plan {
    let mut plan = Plan { addresses: Vec::new(), processes: Vec::new() };
    for (role, port) in ROLES.iter().zip(ports) {
        // This machine only: a worker has no access control of its own.
        let listen = SocketAddr::from((Ipv4Addr::LOCALHOST, *port));
        plan.addresses
            .push(WorkerAddress { name: (*role).to_owned(), url: format!("http://{listen}") });
        let args: [OsString; 7] = [
            "serve".into(),
            "--listen".into(),
            listen.to_string().into(),
            "--profile".into(),
            (*role).into(),
            "--data-dir".into(),
            data_dir.into(),
        ];
        plan.processes.push(WorkerProcess {
            name: (*role).to_owned(),
            program: program.to_path_buf(),
            args: args.into(),
            env: Vec::new(),
        });
    }
    plan
}

/// The path of a program installed in the same folder as the running executable, which is
/// where every package puts the simulated worker.
fn beside_this_executable(name: &str) -> anyhow::Result<PathBuf> {
    let own = std::env::current_exe().context("cannot tell where glaise itself is installed")?;
    let program = own.with_file_name(format!("{name}{}", std::env::consts::EXE_SUFFIX));
    if !program.is_file() {
        bail!("the demo needs {} beside glaise, and it is not there", program.display());
    }
    Ok(program)
}

/// Ports nobody listens on, chosen by the system. They are held together so that the same one
/// is not given twice, then released for the workers: another program could take one in
/// between, and the worker that then cannot listen says so in its log.
pub(super) fn free_local_ports(count: usize) -> std::io::Result<Vec<u16>> {
    let held = (0..count)
        .map(|_| TcpListener::bind((Ipv4Addr::LOCALHOST, 0)))
        .collect::<Result<Vec<_>, _>>()?;
    held.iter().map(|listener| Ok(listener.local_addr()?.port())).collect()
}

#[cfg(test)]
mod tests {
    use std::collections::HashSet;

    use super::*;

    #[test]
    fn each_role_gets_a_worker_on_its_own_local_port() {
        let ports = [4001, 4002, 4003, 4004, 4005, 4006];
        let plan = workers(Path::new("/opt/glaise/bin/mock"), Path::new("/var/lib/glaise"), &ports);

        let names: Vec<&str> = plan.addresses.iter().map(|worker| worker.name.as_str()).collect();
        assert_eq!(names, ROLES);
        assert_eq!(plan.addresses[0].url, "http://127.0.0.1:4001");
        assert_eq!(plan.addresses[5].url, "http://127.0.0.1:4006");

        assert_eq!(plan.processes.len(), ROLES.len());
        let rig = &plan.processes[3];
        assert_eq!(rig.name, "rig");
        assert_eq!(rig.program, Path::new("/opt/glaise/bin/mock"));
        let args: Vec<&str> = rig.args.iter().map(|arg| arg.to_str().unwrap()).collect();
        assert_eq!(
            args,
            [
                "serve",
                "--listen",
                "127.0.0.1:4004",
                "--profile",
                "rig",
                "--data-dir",
                "/var/lib/glaise"
            ]
        );
    }

    #[test]
    fn free_ports_are_all_different() {
        let ports = free_local_ports(ROLES.len()).expect("free ports");
        assert_eq!(ports.len(), ROLES.len());
        assert_eq!(ports.iter().collect::<HashSet<_>>().len(), ROLES.len());
        assert!(ports.iter().all(|port| *port != 0));
    }
}
