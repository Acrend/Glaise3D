# syntax=docker/dockerfile:1
# The desktop application for Linux: Glaise3D in a window of its own, as one AppImage (ADR 0058).
# The window is Electron; the control plane, the simulated worker and the interface it shows are
# those of the Linux archive, taken from it unchanged, so the archive must be built first.
#
#   task package:linux package:appimage    (writes data/dist/Glaise3D-<version>-x86_64.AppImage)
#
# x86_64 only: the archive given must be the x86_64 one.

FROM node:26.14.0-trixie-slim AS build
# squashfs-tools: to make the AppImage again without the libraries nobody loads (see below).
# No pinned apt versions: the mirrors drop a revision when the next one is out.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install --yes --no-install-recommends squashfs-tools \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
# The lock file covers every workspace, so npm needs each manifest even to install one of them.
COPY package.json package-lock.json ./
COPY desktop/package.json desktop/
COPY docs/package.json docs/
COPY e2e/package.json e2e/
COPY ui/package.json ui/
RUN --mount=type=cache,target=/root/.npm npm ci --workspace desktop
COPY version.txt ./
COPY desktop desktop

# The archive comes from data/dist, given as the build context named `archive`. Its checksum is
# verified, then its files are laid out as the window expects them: bin/, share/ui/, the licence.
WORKDIR /archive
RUN --mount=type=bind,from=archive,target=/archive \
    name="glaise3d-$(cat /src/version.txt)-linux-x86_64" \
 && sha256sum -c "$name.tar.gz.sha256" \
 && mkdir /src/desktop/resources \
 && tar -xzf "$name.tar.gz" --strip-components=1 -C /src/desktop/resources

# The sources say 0.0.0: a released package is named after the version of its tag, written to
# version.txt by the release workflow. electron-builder downloads Electron and the AppImage
# tools once; they are kept between builds.
WORKDIR /src/desktop
RUN --mount=type=cache,target=/root/.cache/electron \
    --mount=type=cache,target=/root/.cache/electron-builder \
    npm run build \
 && npx electron-builder --linux --publish never \
        --config.extraMetadata.version="$(cat ../version.txt)" \
 && test -x dist/linux-unpacked/resources/bin/uv \
 && test -f dist/linux-unpacked/resources/share/glaise3d/workers/engines/src/glaise_engines/__main__.py

# electron-builder puts six libraries of its AppImage tools into every AppImage, under usr/lib
# (libappindicator3, libindicator3, libgconf-2, libnotify, libXss, libXtst), without their
# licences, and has no setting to leave them out. The programs of Electron need none of them;
# Electron looks for libnotify only to show a notification of the system, which the window never
# does. So the AppImage is made again without them: the same runtime (the first bytes of the
# file, up to the offset it gives itself), then its files compressed the same way. The licence
# of that runtime, which names what it is linked with, joins those of Electron and Chromium
# (desktop/linux/): it is the file of the runtime's sources at the commit checked here, so a new
# runtime stops the build until its licence is read again.
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN built="dist/Glaise3D-$(cat ../version.txt)-x86_64.AppImage" \
 && "$built" --appimage-version 2>&1 | grep --fixed-strings type2-runtime/commit/dd6cebe \
 && offset="$("$built" --appimage-offset)" \
 && unsquashfs -quiet -no-progress -offset "$offset" -dest /tmp/AppDir "$built" \
 && rm -r /tmp/AppDir/usr/lib \
 && cp linux/LICENSE.appimage-runtime.txt /tmp/AppDir/ \
 && mksquashfs /tmp/AppDir /tmp/files.squashfs -quiet -no-progress -exit-on-error \
        -comp zstd -b 131072 -no-fragments -no-xattrs -all-root \
 && mkdir /dist \
 && head --bytes "$offset" "$built" > "/dist/$(basename "$built")" \
 && cat /tmp/files.squashfs >> "/dist/$(basename "$built")" \
 && chmod 755 "/dist/$(basename "$built")" \
 && rm -r /tmp/AppDir /tmp/files.squashfs
# The checksum names the file alone, as `sha256sum -c` run beside it expects.
WORKDIR /dist
RUN for file in Glaise3D-*.AppImage; do sha256sum "$file" > "$file.sha256"; done

# Only the AppImage and its checksum leave the build (`--output`).
FROM scratch AS appimage
COPY --from=build /dist/ /
