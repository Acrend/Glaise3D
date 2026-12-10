//! The rules of the control plane, as plain functions over plain data.
//!
//! Nothing here opens a socket, a file or a database: the server gathers the facts, asks these
//! functions what to do, and carries it out. That keeps every decision testable without a
//! worker, a GPU or a clock.
//!
//! - [`access`]: when a token is asked for, who is kept waiting, which writes are refused.
//! - [`chain`]: which jobs follow a job that succeeded.
//! - [`engines`]: what the engines of the workers are in, and what may be done to them.
//! - [`job`]: which state a job may move to.
//! - [`schedule`]: which waiting jobs may start now.
//! - [`memory`]: which models must leave the GPU or the RAM before another one works.
//! - [`model`]: which model a task can run with.
//! - [`picture`]: what kind of picture a file brought by a user is.
//! - [`prototype`]: what an item of a library of the prototype becomes here.
//! - [`lineage`]: which job a new job is made from.
//! - [`review`]: how the marks of a quality review become one mark out of 100.
//! - [`restart`]: when a worker process that stopped is started again.

pub mod access;
pub mod chain;
pub mod engines;
pub mod job;
pub mod lineage;
pub mod memory;
pub mod model;
pub mod picture;
pub mod prototype;
pub mod restart;
pub mod review;
pub mod schedule;
