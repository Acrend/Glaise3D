#!/bin/sh
# Smoke test of the Linux archive, run by `task test:archive` inside a bare Alpine container:
# no glibc, no Docker, nothing installed, as on a machine that has never seen Glaise3D. It checks
# the checksum, unpacks the archive as a user would, starts the demo, waits until the control
# plane reaches the six simulated workers it started and serves the interface, then stops it and
# checks that no worker is left running. It then starts the demo again and kills the control
# plane, which gets no chance to stop anything: no worker may outlive it either. Last, it starts
# the studio, with no engine installed, and checks that it lists the engines it can install.
#
#   scripts/archive-smoke.sh <folder holding the archive and its .sha256>
set -eu

dist=$1
arch=$(uname -m)
cd "$dist"
archive=$(ls glaise3d-*-linux-"$arch".tar.gz)
sha256sum -c "$archive.sha256"

work=$(mktemp -d)
tar -xzf "$archive" -C "$work"
root="$work/${archive%.tar.gz}"
export HOME="$work/home" GLAISE_MOCK_SPEED=0.2
url=http://127.0.0.1:7900
demo=""

fail() {
    echo "archive smoke test: $1" >&2
    [ -z "$demo" ] || kill -KILL "$demo" 2>/dev/null || true
    exit 1
}

# Up to 30 seconds for the six workers to be reached.
wait_for_six_workers() {
    tries=0
    while :; do
        system=$(wget -qO- "$url/api/v1/system" 2>/dev/null || true)
        reached=$(printf '%s' "$system" | grep -o '"reachable":true' | wc -l)
        [ "$reached" -eq 6 ] && break
        tries=$((tries + 1))
        [ "$tries" -lt 60 ] || fail "the control plane did not reach the six workers: $system"
        sleep 0.5
    done
}

# The processes of the demo that still run. A process that ended and that nobody collected (a
# zombie: this container has no init process to collect orphans) does not count.
running() {
    for pid in $(pgrep -f glaise-mock-worker || true) $(pgrep -x glaise || true); do
        grep -q '^[0-9]* ([^)]*) Z' "/proc/$pid/stat" 2>/dev/null || echo "$pid"
    done
}

# Up to 15 seconds for the control plane to end; a test that waited for ever would hide the
# very failure it is here to catch.
wait_for_its_end() {
    tries=0
    while [ -d "/proc/$demo" ] && ! grep -q '^[0-9]* ([^)]*) Z' "/proc/$demo/stat" 2>/dev/null; do
        tries=$((tries + 1))
        [ "$tries" -lt 30 ] || fail "the control plane did not end"
        sleep 0.5
    done
}

# Up to 5 seconds for every process of the demo to be gone.
wait_until_none_runs() {
    tries=0
    while [ -n "$(running)" ]; do
        tries=$((tries + 1))
        [ "$tries" -lt 10 ] || fail "$1: $(running | tr '\n' ' ')"
        sleep 0.5
    done
}

"$root/glaise-demo" &
demo=$!
wait_for_six_workers
printf '%s' "$system" | grep -q '"mode":"demo"' || fail "the application is not in demo mode: $system"
wget -qO- "$url/" | grep -qi '<html' || fail "the interface is not served"
for worker in image shape judge rig animation assembly; do
    [ -s "$HOME/.local/share/glaise3d-demo/logs/$worker.log" ] || fail "the $worker worker has no log"
done
echo "archive smoke test: six workers reached, interface served, a log per worker"

# Stop it as a service manager would. (Not with SIGINT: a shell that is not interactive starts
# background commands with SIGINT ignored, so the demo started here never sees it. Ctrl-C in a
# terminal reaches it, as a foreground command.) Nothing may be left behind.
kill -TERM "$demo"
wait_for_its_end
wait "$demo" || fail "the control plane did not end well when asked to stop"
wait_until_none_runs "processes are left after the demo stopped"
echo "archive smoke test: stopped cleanly"

# Kill the control plane: the workers must end with it, though nobody stops them.
"$root/glaise-demo" &
demo=$!
wait_for_six_workers
kill -KILL "$demo"
wait_for_its_end
wait "$demo" || true
wait_until_none_runs "workers outlived a control plane that was killed"
echo "archive smoke test: no worker outlives a killed control plane"

# The studio, with no engine installed: the control plane starts no worker and tells which
# engines can be installed, and the uv that installs them runs here, with no C library to lean
# on. Nothing is installed: that needs the internet, and a GPU for most engines.
"$root/bin/uv" --version >/dev/null || fail "the uv of the archive does not run"
[ -f "$root/share/glaise3d/workers/engines/src/glaise_engines/__main__.py" ] \
    || fail "the installer of the engines is not in the archive"
"$root/glaise-studio" &
demo=$!
tries=0
while :; do
    system=$(wget -qO- "$url/api/v1/system" 2>/dev/null || true)
    case "$system" in *'"engines":{'*'"worker":"assembly","state":"absent"'*) break ;; esac
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] || fail "the studio does not list its engines: $system"
    sleep 0.5
done
kill -TERM "$demo"
wait_for_its_end
wait "$demo" || true
echo "archive smoke test: the studio lists its engines"
