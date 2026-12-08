#!/bin/sh
# Tests scripts/build-images.sh against a stub of `docker` that reports a given memory and
# number of processors and records every call. Needs only a POSIX shell.
# Usage: scripts/test-build-images.sh
# Each check is a string evaluated later by `check`, which reads $status: hence the two codes.
# shellcheck disable=SC2016,SC2034
set -eu

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# The stub: `docker info` answers from MEM (bytes) and CPUS, `compose config --services` lists
# three services (or fails, when COMPOSE_FAILS is set), and every build is appended to `calls`
# with the files the shape image may compile at once.
mkdir "$work/bin"
cat > "$work/bin/docker" << 'EOF'
#!/bin/sh
case "$*" in
  "info --format {{.NCPU}}") echo "$CPUS" ;;
  "info --format {{.MemTotal}}") echo "$MEM" ;;
  *"config --services")
    if [ -n "${COMPOSE_FAILS:-}" ]; then echo "stub docker: no such compose file" >&2; exit 1; fi
    printf 'glaise\nshape\njudge\n' ;;
  *" build"*) printf '%s shape=%s\n' "$*" "${GLAISE_SHAPE_BUILD_JOBS:-unset}" >> "$STATE/calls" ;;
  *) echo "stub docker: unexpected call: $*" >&2; exit 2 ;;
esac
EOF
chmod +x "$work/bin/docker"

failures=0

# Runs a case: $1 its name, $2 the memory Docker reports in MiB, $3 its processors, $4 the
# GLAISE_BUILD_MEMORY the person sets, if any. The status is kept in $status, the output in
# $STATE/out.
run() {
  name="$1"
  export STATE="$work/$name"
  mkdir "$STATE"
  : > "$STATE/calls"
  status=0
  PATH="$work/bin:$PATH" MEM=$(($2 * 1048576)) CPUS="$3" GLAISE_BUILD_MEMORY="${4:-}" \
    sh "$here/build-images.sh" docker compose -f compose.yaml > "$STATE/out" 2>&1 || status=$?
}

check() {
  if ! eval "$2"; then
    echo "FAIL [$name] $1"
    sed 's/^/    calls: /' "$STATE/calls"
    sed 's/^/    out:   /' "$STATE/out"
    failures=$((failures + 1))
  fi
}

builds() { grep -c " build" "$STATE/calls"; }
called() { grep -q -- "$1" "$STATE/calls"; }

# What machines sold with 8, 16, 32 and 128 GB report: a little less.
run eight-gb 7800 8
check "succeeds" '[ "$status" -eq 0 ]'
check "builds the images one after another" '[ "$(builds)" -eq 3 ] && called "build shape shape="'
check "compiles 1 file at once for shape" '[ "$(grep -c "shape=1$" "$STATE/calls")" -eq 3 ]'

run sixteen-gb 15700 16
check "compiles 2 files at once for shape" 'called "build shape shape=2$"'

run thirty-two-gb-two-cpus 32000 2
check "never more files than processors" 'called "build shape shape=2$"'

run thirty-two-gb 32000 16
check "compiles 4 files at once for shape" 'called "build shape shape=4$"'

run large 128000 28
check "builds every image at once" '[ "$(builds)" -eq 1 ] && called "compose -f compose.yaml build shape="'
check "gives the shape image half the memory" 'called "build shape=7$"'

run too-small 6000 4
check "refuses" '[ "$status" -eq 1 ]'
check "says what to do instead" 'grep -q "task up:release:gpu" "$STATE/out"'
check "builds nothing" '[ "$(builds)" -eq 0 ]'

run as-small 128000 28 8
check "builds as if the machine had 8 GB" '[ "$(builds)" -eq 3 ] && called "build shape shape=1$"'

run not-a-number 128000 28 eight
check "refuses a memory that is not a number" '[ "$status" -eq 2 ] && [ "$(builds)" -eq 0 ]'

# A compose command that cannot list the services (a missing file, a mistake in one) fails the
# build: it must not end as a success with nothing built.
export COMPOSE_FAILS=1
run compose-fails 15700 16
unset COMPOSE_FAILS
check "fails when compose cannot list the services" '[ "$status" -ne 0 ]'
check "builds nothing" '[ "$(builds)" -eq 0 ]'

# `--shape-jobs` prints the number alone and builds nothing (`task build:nvdiffrast-wheel`).
name=shape-jobs
export STATE="$work/$name"
mkdir "$STATE"
: > "$STATE/calls"
status=0
PATH="$work/bin:$PATH" MEM=$((128000 * 1048576)) CPUS=28 GLAISE_BUILD_MEMORY="" \
  sh "$here/build-images.sh" --shape-jobs > "$STATE/out" 2>&1 || status=$?
check "prints the files compiled at once, alone" '[ "$status" -eq 0 ] && [ "$(cat "$STATE/out")" = 7 ]'
check "builds nothing" '[ "$(builds)" -eq 0 ]'

if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) of build-images.sh failed"
  exit 1
fi
echo "OK: build-images.sh passed every case"
