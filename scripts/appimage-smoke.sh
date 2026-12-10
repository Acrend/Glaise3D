#!/bin/sh
# Smoke test of the AppImage, run by `task test:appimage` on clean desktop systems (one container
# per distribution, docker/dev/desktop-system.Dockerfile), as an ordinary user who downloaded
# the file: the checksum, then the file itself is started, with no FUSE 2 library on the system.
# It checks that the window shows the interface of the control plane it started, that the six
# simulated workers are reached, that asking the window to quit leaves no process, and that
# killing it leaves none either. What the window does beyond starting is tested once, by the
# browser tests of e2e/desktop.
#
#   scripts/appimage-smoke.sh <the AppImage, with its .sha256 beside it>
set -eu

cd "$(dirname "$1")"
appimage=$(basename "$1")
sha256sum -c "$appimage.sha256"

# The AppImage runtime of electron-builder's first toolset needed libfuse.so.2, which current
# distributions no longer install. A system that has it would prove nothing here.
if ldconfig -p | grep -q 'libfuse\.so\.2'; then
    echo "AppImage smoke test: this system has the FUSE 2 library, the test needs one without" >&2
    exit 1
fi

work=$(mktemp -d)
cp "$appimage" "$work/Glaise3D.AppImage"
chmod +x "$work/Glaise3D.AppImage"
export HOME="$work/home" GLAISE_MOCK_SPEED=0.2
mkdir "$HOME"
log="$HOME/.local/share/glaise3d-demo/logs/window.log"
# Chromium's own port for tools: the one way to ask the window which page it shows.
tools=http://127.0.0.1:9222
# No request of this test waits longer than this.
ask() {
    curl -fsS --max-time 5 "$@"
}

Xvfb :99 -screen 0 1440x900x24 -nolisten tcp >/dev/null 2>&1 &
xvfb=$!
export DISPLAY=:99

fail() {
    echo "AppImage smoke test: $1" >&2
    echo "--- output of the AppImage" >&2
    cat "$work/output" >&2 || true
    echo "--- window.log" >&2
    cat "$log" >&2 || true
    pkill -KILL -x glaise3d 2>/dev/null || true
    kill "$xvfb" 2>/dev/null || true
    exit 1
}

# Among these processes, those that still run. One that ended and that nobody collected (a
# zombie: this container has no init process) does not count.
alive() {
    for pid in "$@"; do
        grep -q '^[0-9]* ([^)]*) Z' "/proc/$pid/stat" 2>/dev/null || echo "$pid"
    done
}

# The processes of the application that still run: the file itself, which stays to hold what it
# mounted, the window and what Chromium starts for it (all named glaise3d), the control plane,
# its workers.
running() {
    # shellcheck disable=SC2046 # a list of process numbers, split on purpose
    alive $(pgrep -f "^$work/Glaise3D.AppImage" || true) $(pgrep -x glaise3d || true) \
        $(pgrep -x glaise || true) $(pgrep -f glaise-mock-worker || true)
}

# The window itself: the one process named glaise3d that was not started by another.
window() {
    # shellcheck disable=SC2046
    for pid in $(alive $(pgrep -x glaise3d || true)); do
        parent=$(ps -o ppid= -p "$pid" | tr -d ' ')
        [ "$(ps -o comm= -p "$parent" 2>/dev/null)" = glaise3d ] || echo "$pid"
    done
}

# How many times the window wrote where its control plane listens.
times_said() {
    grep -c ' the control plane listens on ' "$log" 2>/dev/null || true
}

# Starts the file and waits, up to 30 seconds, until the window has written where the control
# plane it started listens (`url`) and the six workers are reached there.
start() {
    said=$(times_said)
    # The demo, even where the container sees the NVIDIA driver of its host.
    "$work/Glaise3D.AppImage" --demo --remote-debugging-port=9222 >"$work/output" 2>&1 &
    tries=0 url='' system=''
    while :; do
        if [ "$(times_said)" -gt "${said:-0}" ]; then
            url=$(sed -n 's/^.* the control plane listens on //p' "$log" | tail -n 1)
            system=$(ask "$url/api/v1/system" 2>/dev/null || true)
            reached=$(printf '%s' "$system" | grep -o '"reachable":true' | wc -l)
            [ "$reached" -eq 6 ] && break
        fi
        tries=$((tries + 1))
        [ "$tries" -lt 60 ] || fail "no control plane that reaches the six workers (address: ${url:-none}): $system"
        sleep 0.5
    done
}

# Up to 20 seconds for every process of the application to be gone.
wait_until_none_runs() {
    tries=0
    while [ -n "$(running)" ]; do
        tries=$((tries + 1))
        [ "$tries" -lt 40 ] || fail "$1: $(running | tr '\n' ' ')"
        sleep 0.5
    done
}

start
# Up to 15 seconds for the page of the window to be the interface, loaded.
tries=0
until ask "$tools/json/list" 2>/dev/null | grep -q '"title": "Glaise3D studio"'; do
    tries=$((tries + 1))
    [ "$tries" -lt 30 ] || fail "the window does not show the interface: $(ask "$tools/json/list" 2>&1 || true)"
    sleep 0.5
done
ask "$tools/json/list" | grep -q "\"url\": \"$url/\"" || fail "the window shows another address than $url"
window=$(window)
case $(readlink "/proc/$window/exe") in
    /tmp/.mount_*) echo "AppImage smoke test: started from the file itself, mounted without the FUSE 2 library" ;;
    *) fail "the window does not run from the mounted AppImage: $(readlink "/proc/$window/exe")" ;;
esac
if grep -q -- '--no-sandbox' "$log"; then
    echo "AppImage smoke test: this system refuses the namespaces of Chromium's sandbox, the window runs without it and says so in its log"
else
    echo "AppImage smoke test: Chromium's sandbox runs"
fi
echo "AppImage smoke test: the window shows the interface, six workers reached"

# Asked to quit, as the session does when it ends: nothing may be left behind.
kill -TERM "$window"
wait_until_none_runs "processes are left after the window was asked to quit"
# The control plane ended by itself, on the end of the pipe the window held: a window that had
# to kill it after ten seconds writes another line, and the control plane would not write this.
grep -q ' stopped$' "$log" || fail "the window did not stop its control plane cleanly"
grep -q 'the standard input was closed' "$(dirname "$log")/glaise.log" ||
    fail "the control plane did not stop on the end of its standard input"
echo "AppImage smoke test: stopped cleanly"

# Killed: the control plane and its workers must end with the window, though nobody stops them.
start
kill -KILL "$(window)"
wait_until_none_runs "processes outlived a window that was killed"
echo "AppImage smoke test: nothing outlives a killed window"

kill "$xvfb"
