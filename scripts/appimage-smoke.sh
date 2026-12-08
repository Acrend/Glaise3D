#!/bin/sh
# Smoke test of the AppImage, run by `task test:appimage` on clean desktop systems (one container
# per distribution, docker/dev/desktop-system.Dockerfile), as an ordinary user who downloaded
# the file: the checksum, then the file itself is started, with no FUSE 2 library on the system.
# It checks that the window shows the interface of the control plane it started, that the six
# simulated workers are reached, that asking the window to quit leaves no process, and that
# killing it leaves none either. What the window does beyond starting is tested once, by the
# browser tests of e2e/desktop.
#
#   scripts/appimage-smoke.sh <folder holding the AppImage and its .sha256>
set -eu

dist=$1
cd "$dist"
appimage=$(ls Glaise3D-*-x86_64.AppImage)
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
url=http://127.0.0.1:7900
# Chromium's own port for tools: the one way to ask the window which page it shows.
tools=http://127.0.0.1:9222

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

# The processes of the application that still run: the window and what Chromium starts for it
# (all named glaise3d), the control plane, its workers. One that ended and that nobody
# collected (a zombie: this container has no init process) does not count.
running() {
    for pid in $(pgrep -x glaise3d || true) $(pgrep -x glaise || true) $(pgrep -f glaise-mock-worker || true); do
        grep -q '^[0-9]* ([^)]*) Z' "/proc/$pid/stat" 2>/dev/null || echo "$pid"
    done
}

start() {
    "$work/Glaise3D.AppImage" --remote-debugging-port=9222 >"$work/output" 2>&1 &
    # Up to 30 seconds for the six workers to be reached.
    tries=0
    while :; do
        system=$(curl -fsS "$url/api/v1/system" 2>/dev/null || true)
        reached=$(printf '%s' "$system" | grep -o '"reachable":true' | wc -l)
        [ "$reached" -eq 6 ] && break
        tries=$((tries + 1))
        [ "$tries" -lt 60 ] || fail "the control plane did not reach the six workers: $system"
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
grep -q "the control plane listens on $url" "$log" || fail "the window does not say it started this control plane"
# Up to 15 seconds for the page of the window to be the interface, loaded.
tries=0
until curl -fsS "$tools/json/list" 2>/dev/null | grep -q '"title": "Glaise3D studio"'; do
    tries=$((tries + 1))
    [ "$tries" -lt 30 ] || fail "the window does not show the interface: $(curl -fsS "$tools/json/list" 2>&1 || true)"
    sleep 0.5
done
curl -fsS "$tools/json/list" | grep -q "\"url\": \"$url/\"" || fail "the window shows another address"
window=$(pgrep -o -x glaise3d)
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
grep -q ' stopped$' "$log" || fail "the window did not stop its control plane itself"
echo "AppImage smoke test: stopped cleanly"

# Killed: the control plane and its workers must end with the window, though nobody stops them.
start
kill -KILL "$(pgrep -o -x glaise3d)"
wait_until_none_runs "processes outlived a window that was killed"
echo "AppImage smoke test: nothing outlives a killed window"

kill "$xvfb"
