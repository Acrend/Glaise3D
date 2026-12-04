# Rust toolchain for development and CI: the official image plus the two components it leaves out.
# Used through the Taskfile (`task lint:rust`, `task test:rust`), never to ship the application.
FROM rust:1.100.1-slim-trixie
RUN rustup component add clippy rustfmt
