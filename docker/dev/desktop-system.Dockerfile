# syntax=docker/dockerfile:1
# A desktop system as its installer leaves it, for `task test:appimage`: the libraries every
# desktop has for its own applications (GTK 3, NSS, sound, the X libraries), FUSE 3, and no
# FUSE 2 library. The AppImage is tried there by an ordinary user, on a virtual screen (Xvfb).
# One image per distribution, chosen by SYSTEM (compose.dev.yaml).
ARG SYSTEM=ubuntu:24.04
FROM ${SYSTEM}

# The names of the same libraries differ between distributions and between their versions
# (Ubuntu 24.04 and Debian 13 renamed some with a `t64` suffix). curl and procps are for the
# test script; Xvfb is the screen. No version is pinned: the point is the system as its
# distribution ships it today. DL3040: the script runs `dnf clean all`, which hadolint does not see
# inside a heredoc.
# hadolint ignore=DL3008,DL3040,DL3041
RUN <<SCRIPT
set -eu
. /etc/os-release
case "$ID:$VERSION_ID" in
    ubuntu:22.04)
        libraries="libgtk-3-0 libnss3 libasound2 libgbm1 libxss1 libatk-bridge2.0-0 libcups2" ;;
    ubuntu:* | debian:*)
        libraries="libgtk-3-0t64 libnss3 libasound2t64 libgbm1 libxss1 libatk-bridge2.0-0t64 libcups2t64" ;;
    fedora:*)
        libraries="gtk3 nss alsa-lib mesa-libgbm libXScrnSaver at-spi2-atk cups-libs" ;;
    *)
        echo "no list of libraries for $ID $VERSION_ID" >&2
        exit 1 ;;
esac
if command -v apt-get >/dev/null; then
    apt-get update
    # shellcheck disable=SC2086 # a list of package names, split on purpose
    DEBIAN_FRONTEND=noninteractive apt-get install --yes --no-install-recommends \
        $libraries fuse3 xvfb curl procps ca-certificates
    rm -rf /var/lib/apt/lists/*
else
    # shellcheck disable=SC2086
    dnf install --assumeyes --setopt=install_weak_deps=False \
        $libraries fuse3 xorg-x11-server-Xvfb curl procps-ng util-linux
    dnf clean all
fi
SCRIPT

RUN useradd --create-home --uid 10001 tester
USER 10001
