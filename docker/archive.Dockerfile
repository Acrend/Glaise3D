# syntax=docker/dockerfile:1
# The Linux archive: the control plane (`glaise`), the simulated worker, the interface, the demo
# launcher, and what installs the engines of the real workers (their code and uv, ADR 0063), as
# one .tar.gz that runs without Docker (docs/src/content/docs/architecture/native-packages.md).
#
#   task package:linux      (writes data/dist/glaise3d-<version>-linux-<arch>.tar.gz)
#
# The binaries are linked statically against musl: one file runs on every Linux distribution,
# whatever its C library. The archive is built for the architecture of the machine that builds it;
# the release builds it on an x86_64 and on an aarch64 runner.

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

# ── Control plane and simulated worker, static ──────────────────────────────
FROM rust:1.100.1-slim-trixie AS build
# musl-tools: the C compiler for musl, which compiles the SQLite bundled by rusqlite.
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends musl-tools \
 && rm -rf /var/lib/apt/lists/* \
 && rustup target add "$(uname -m)-unknown-linux-musl"
WORKDIR /src
COPY Cargo.toml Cargo.lock version.txt ./
COPY crates crates
# `touch` and `sharing=locked`: the cache of compiled code is the one of docker/glaise.Dockerfile,
# which says why our own crates are compiled each time, one build after another.
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/target,sharing=locked \
    find Cargo.toml version.txt crates -type f -exec touch {} + \
 && target="$(uname -m)-unknown-linux-musl" \
 && cargo build --release --locked --target "$target" -p glaise-server -p glaise-mock-worker \
 && mkdir /out \
 && cp "target/$target/release/glaise" "target/$target/release/glaise-mock-worker" /out/

# ── uv: installs the engines (a static binary, MIT or Apache-2.0) ───────────
# The version the images of the workers use.
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

# ── The archive ─────────────────────────────────────────────────────────────
FROM debian:13.8-slim AS package
WORKDIR /pkg
COPY version.txt LICENSE NOTICE ./
COPY packaging/linux/README.txt packaging/linux/glaise-demo packaging/linux/glaise-studio ./
COPY --from=build /out/ bin/
COPY --from=uv /uv bin/uv
COPY --from=ui /src/ui/build share/ui/
# The code of the real workers and their locks, which their engines are installed from; where
# `glaise --launch local` looks by default (`--workers-dir`). Their tests stay out.
COPY workers share/glaise3d/workers/
RUN rm -rf share/glaise3d/workers/examples \
 && find share/glaise3d/workers -depth -type d -name tests -exec rm -rf {} +
# One top folder named after the version and the architecture, the usual shape of a release
# archive; owned by nobody in particular, so that unpacking it as a user gives the user's files.
# A cd for the length of this RUN only: WORKDIR would move every instruction below.
# hadolint ignore=DL3003
RUN version="$(cat version.txt)" \
 && name="glaise3d-${version}-linux-$(uname -m)" \
 && mkdir "/stage" && mv /pkg "/stage/$name" \
 && chmod 0755 "/stage/$name/glaise-demo" "/stage/$name/glaise-studio" "/stage/$name/bin/"* \
 && mkdir /dist \
 && tar --create --gzip --owner=0 --group=0 --numeric-owner --sort=name \
        --file "/dist/$name.tar.gz" --directory /stage "$name" \
 && cd /dist && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256"

# Only the archive and its checksum leave the build (`--output`).
FROM scratch AS archive
COPY --from=package /dist/ /
