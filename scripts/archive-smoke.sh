#!/bin/sh
# Smoke test of the Linux archive, run by `task test:archive` inside a bare Alpine container:
# no glibc, no Docker, nothing installed, as on a machine that has never seen Glaise3D. It checks
# the checksum, unpacks the archive as a user would, starts the demo, waits until the control
# plane reaches the six simulated workers and serves the interface, then stops it and checks that
# no worker is left running.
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

"$root/glaise-demo" &
demo=$!

fail() {
    echo "archive smoke test: $1" >&2
    kill -TERM "$demo" 2>/dev/null || true
    exit 1
}

# Up to 30 seconds for the six workers to be reached.
url=http://127.0.0.1:7900
tries=0
while :; do
    system=$(wget -qO- "$url/api/v1/system" 2>/dev/null || true)
    reached=$(printf '%s' "$system" | grep -o '"reachable":true' | wc -l)
    [ "$reached" -eq 6 ] && break
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] || fail "the control plane did not reach the six workers: $system"
    sleep 0.5
done
printf '%s' "$system" | grep -q '"mode":"demo"' || fail "the application is not in demo mode: $system"
wget -qO- "$url/" | grep -qi '<html' || fail "the interface is not served"
echo "archive smoke test: six workers reached, interface served"

# Stop it as a service manager would. (Not with SIGINT: a shell that is not interactive starts
# background commands with SIGINT ignored, so the demo started here never sees it. Ctrl-C in a
# terminal reaches it, as a foreground command.) Nothing may be left behind.
kill -TERM "$demo"
wait "$demo" || true
sleep 1
if pgrep -f glaise-mock-worker >/dev/null || pgrep -x glaise >/dev/null; then
    fail "processes are left after the demo stopped"
fi
echo "archive smoke test: stopped cleanly"
