#!/bin/sh
# Refuses a release tag that is not vX.Y.Z (or vX.Y.Z-suffix), that was not pushed by the owner
# of the repository, or that points to a commit outside the main branch.
# Usage: scripts/check-release-tag.sh <tag> <who pushed it> <owner> <main branch ref>
set -eu

tag="$1"
actor="$2"
owner="$3"
main="$4"

fail() {
  echo "::error::$1" >&2
  exit 1
}

if ! printf '%s\n' "$tag" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$'; then
  fail "'$tag' is not a release tag such as v0.9.0 or v1.0.0-rc.1"
fi

if [ "$actor" != "$owner" ]; then
  fail "the tag $tag was pushed by $actor: only $owner cuts a release"
fi

if ! git merge-base --is-ancestor "refs/tags/$tag" "$main"; then
  fail "the tag $tag does not point to a commit of $main"
fi

echo "OK: $tag, pushed by $actor, is on $main"
