# syntax=docker/dockerfile:1
# The Glaise3D application image: the control plane (`glaise`), the interface it serves, and the
# simulated worker (`glaise-mock-worker`) used by the demo and the tests.
#
#   docker compose -f compose.yaml -f compose.build.yaml up --build     (or: task up)
#
# Three stages, so that compilers and node_modules never reach the image that runs.

# ── Interface: static files ─────────────────────────────────────────────────
FROM node:26.14.0-trixie-slim AS ui
WORKDIR /src
# The lock file covers every workspace, so npm needs each manifest even to install one of them.
COPY package.json package-lock.json ./
COPY docs/package.json docs/
COPY e2e/package.json e2e/
COPY ui/package.json ui/
RUN --mount=type=cache,target=/root/.npm npm ci --workspace ui
COPY ui ui
RUN npm run build --workspace ui

# ── Control plane and simulated worker: two binaries ────────────────────────
FROM rust:1.100.1-slim-trixie AS build
WORKDIR /src
COPY Cargo.toml Cargo.lock version.txt ./
COPY crates crates
# Downloaded crates and compiled dependencies are kept in build caches: after a change to our
# own code, only our own crates are compiled again. All of them, each time this step runs: the
# cache of compiled code serves every checkout built by the same Docker, and cargo decides by
# dates. Sources older than what another checkout left there would pass for compiled already,
# and its binaries would go into this image. Hence `touch`, which makes these sources the newest,
# and `sharing=locked`, which makes a second build wait until this step is over.
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/target,sharing=locked \
    find Cargo.toml version.txt crates -type f -exec touch {} + \
 && cargo build --release --locked -p glaise-server -p glaise-mock-worker \
 && mkdir /out \
 && cp target/release/glaise target/release/glaise-mock-worker /out/

# ── What runs ───────────────────────────────────────────────────────────────
FROM debian:13.8-slim
# An unprivileged user, and a data directory it owns: a fresh volume mounted there inherits it.
RUN useradd --system --uid 10001 --user-group --no-create-home glaise \
 && install --directory --owner glaise --group glaise /data
COPY --from=build /out/ /usr/local/bin/
COPY --from=ui /src/ui/build /usr/share/glaise/ui
ENV GLAISE_LISTEN=0.0.0.0:8080 \
    GLAISE_DATA_DIR=/data \
    GLAISE_UI_DIR=/usr/share/glaise/ui
USER glaise
VOLUME /data
EXPOSE 8080
ENTRYPOINT ["glaise"]
CMD ["serve"]
