# syntax=docker/dockerfile:1
# The desktop application for Linux: Glaise3D in a window of its own, as one AppImage (ADR 0058).
# The window is Electron; the control plane, the simulated worker and the interface it shows are
# those of the Linux archive, taken from it unchanged, so the archive must be built first.
#
#   task package:linux package:appimage    (writes data/dist/Glaise3D-<version>-x86_64.AppImage)
#
# x86_64 only: the archive given must be the x86_64 one.

FROM node:26.14.0-trixie-slim AS build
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
 && mkdir /dist \
 && cp dist/Glaise3D-*.AppImage /dist/
# The checksum names the file alone, as `sha256sum -c` run beside it expects.
WORKDIR /dist
RUN for file in Glaise3D-*.AppImage; do sha256sum "$file" > "$file.sha256"; done

# Only the AppImage and its checksum leave the build (`--output`).
FROM scratch AS appimage
COPY --from=build /dist/ /
