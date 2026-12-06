#!/bin/sh
# Tests scripts/publish-release.sh against a stub of `gh` that answers from files and records
# every call. Needs only a POSIX shell, awk and sha256sum.
# Usage: scripts/test-publish-release.sh
# Each check is a string evaluated later by `check`, which reads $status: hence the two codes.
# shellcheck disable=SC2016,SC2034
set -eu

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# The stub: the release list and the asset list come from files, a file named fail-list makes the
# release list fail like an HTTP error, and every call is appended to `calls`.
mkdir "$work/bin"
cat > "$work/bin/gh" << 'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$STATE/calls"
case "$1 $2 $3" in
  "api --paginate repos/acme/app/releases?per_page=100")
    if [ -e "$STATE/fail-list" ]; then echo "HTTP 503: Service Unavailable" >&2; exit 1; fi
    cat "$STATE/releases.tsv" ;;
  "api --paginate repos/acme/app/releases/"*) cat "$STATE/assets.tsv" ;;
  "release create "* | "release upload "* | "release edit "*) ;;
  *) echo "stub gh: unexpected call: $*" >&2; exit 2 ;;
esac
EOF
chmod +x "$work/bin/gh"

mkdir "$work/dist"
printf 'archive\n' > "$work/dist/app.tar.gz"
printf 'sum\n' > "$work/dist/app.tar.gz.sha256"
archive_digest="sha256:$(sha256sum "$work/dist/app.tar.gz" | cut -d ' ' -f 1)"

failures=0
tab=$(printf '\t')

# Sets up a case: $1 its name, $2 the release list, $3 the asset list.
start() {
  name="$1"
  export STATE="$work/$name"
  mkdir "$STATE"
  printf '%s' "$2" > "$STATE/releases.tsv"
  printf '%s' "$3" > "$STATE/assets.tsv"
  : > "$STATE/calls"
}

# Runs the script for a tag; its status is kept in $status, its output in $STATE/out.
run() {
  status=0
  PATH="$work/bin:$PATH" GITHUB_REPOSITORY=acme/app \
    sh "$here/publish-release.sh" "$1" "$work/dist" > "$STATE/out" 2>&1 || status=$?
}

check() {
  if ! eval "$2"; then
    echo "FAIL [$name] $1"
    sed 's/^/    calls: /' "$STATE/calls"
    sed 's/^/    out:   /' "$STATE/out"
    failures=$((failures + 1))
  fi
}

called() { grep -q -- "$1" "$STATE/calls"; }

start missing "" ""
run v1.2.0
check "succeeds" '[ "$status" -eq 0 ]'
check "creates a draft with generated notes" 'called "release create v1.2.0 .*--generate-notes --draft"'
check "attaches both files" '[ "$(grep -c "release upload" "$STATE/calls")" -eq 2 ]'
check "publishes it" 'called "release edit v1.2.0 .*--draft=false"'

start missing-pre "" ""
run v1.2.0-rc.1
check "creates a pre-release" 'called "release create v1.2.0-rc.1 .*--draft --prerelease"'

start owner-release "v1.2.0${tab}42${tab}false${tab}owner
" "app.tar.gz${tab}${archive_digest}
"
run v1.2.0
check "succeeds" '[ "$status" -eq 0 ]'
check "never creates" '! called "release create"'
check "reads the files of release 42" 'called "releases/42/assets"'
check "skips the file already attached" '! called "release upload .*app.tar.gz$"'
check "attaches the missing file" 'called "release upload .*app.tar.gz.sha256$"'
check "leaves the release as it is" '! called "release edit"'

start owner-draft "v1.2.0${tab}42${tab}true${tab}owner
" ""
run v1.2.0
check "keeps the owner's draft a draft" '! called "release edit"'
check "never creates" '! called "release create"'

start interrupted "v0.9.0${tab}7${tab}false${tab}github-actions[bot]
v1.2.0${tab}43${tab}true${tab}github-actions[bot]
" "app.tar.gz${tab}${archive_digest}
"
run v1.2.0
check "succeeds" '[ "$status" -eq 0 ]'
check "never creates" '! called "release create"'
check "attaches only the missing file" '[ "$(grep -c "release upload" "$STATE/calls")" -eq 1 ]'
check "publishes the draft it left" 'called "release edit v1.2.0 .*--draft=false"'

start conflict "v1.2.0${tab}42${tab}false${tab}owner
" "app.tar.gz${tab}sha256:0000
"
run v1.2.0
check "fails" '[ "$status" -ne 0 ]'
check "says why" 'grep -q "other content" "$STATE/out"'
check "replaces nothing" '! called "release upload .*app.tar.gz$"'

start lookup-fails "" ""
: > "$STATE/fail-list"
run v1.2.0
check "fails" '[ "$status" -ne 0 ]'
check "says why" 'grep -q "could not list the releases" "$STATE/out"'
check "creates nothing" '! called "release create"'

if [ "$failures" -ne 0 ]; then
  echo "$failures check(s) of publish-release.sh failed"
  exit 1
fi
echo "OK: publish-release.sh passed every case"
