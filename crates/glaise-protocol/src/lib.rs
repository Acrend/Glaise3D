//! The contracts of Glaise3D, defined once.
//!
//! - [`worker`]: what the control plane and a model worker say to each other (worker protocol v1).
//! - [`api`]: what the interface and other clients say to the control plane (public API v1).
//! - [`common`]: the shapes both contracts share.
//! - [`review`]: what a quality review says, carried in the result of a review task.
//!
//! OpenAPI documents are generated from these types and committed under `protocol/`. The Python
//! worker SDK and the TypeScript client are generated from those documents, so a change here that
//! breaks a consumer shows up as a failing build, not as a job failing on a GPU.
//!
//! This crate holds data shapes only. Rules about them (which state may follow which, what may
//! run when) live in `glaise-core`.

pub mod api;
pub mod common;
pub mod review;
pub mod worker;
