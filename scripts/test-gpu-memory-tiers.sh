#!/bin/sh
# Tests how scripts/gpu-memory-tiers.sh reads the VRAM budgets it is given, against a stub of
# `docker` that records its arguments instead of starting the measure. Needs only a POSIX shell.
# Usage: scripts/test-gpu-memory-tiers.sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
# An absolute path: the script under test changes directory before it calls `docker`.
work=$(cd "$(mktemp -d)" && pwd)
trap 'rm -rf "$work"' EXIT

# The stub writes one argument per line: the budgets travel as `-e` then `TIERS=<list>`.
mkdir "$work/bin"
cat > "$work/bin/docker" << 'EOF'
#!/bin/sh
printf '%s\n' "$@" > "$STATE/arguments"
EOF
chmod +x "$work/bin/docker"

failures=0

# Runs the script with the arguments that follow the name of the case, then compares the list of
# budgets the measure would receive with $expected.
expect() {
  name="$1"
  expected="$2"
  shift 2
  export STATE="$work/$name"
  mkdir "$STATE"
  PATH="$work/bin:$PATH" sh "$here/gpu-memory-tiers.sh" "$@" > "$STATE/out" 2>&1
  got=$(awk 'previous == "-e" && sub(/^TIERS=/, "") { print } { previous = $0 }' "$STATE/arguments")
  if [ "$got" != "$expected" ]; then
    echo "FAIL [$name] the measure receives the budgets '$got', expected '$expected'"
    failures=$((failures + 1))
  fi
}

expect no-argument "10800 6700"
expect one-budget "6900" 6900
expect one-quoted-list "9000 5000" "9000 5000"
# What `task test:gpu:tiers -- "9000 5000"` passes: Task splits the list in two arguments.
expect two-arguments "9000 5000" 9000 5000
# What `task test:gpu:tiers` passes without a list: one empty argument. Two for `-- " "`.
expect one-empty-argument "10800 6700" ""
expect two-empty-arguments "10800 6700" "" ""

if [ "$failures" -gt 0 ]; then
  echo "$failures check(s) failed"
  exit 1
fi
echo "OK: gpu-memory-tiers.sh passed every case"
