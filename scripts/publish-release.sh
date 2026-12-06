#!/bin/sh
# Publishes the GitHub release of a tag with the files of a folder attached. It can be run again
# after a failure, and it accepts a release that already exists:
#   - one made by hand by the owner keeps its text and its draft state, and gets the files it lacks;
#   - a draft left by an interrupted run (its author is the workflow's bot) gets the files it
#     lacks, then is published.
# A file already attached is skipped when its digest matches, and stops the run when it differs:
# a published download is never replaced.
# Usage: scripts/publish-release.sh <tag> <folder of files>   (GH_TOKEN and GITHUB_REPOSITORY set)
# Tested by scripts/test-publish-release.sh.
set -eu

tag="$1"
dir="$2"
repo="${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is not set}"
bot="${RELEASE_BOT:-github-actions[bot]}"

fail() {
  echo "::error::$1" >&2
  exit 1
}

# A tag such as v1.0.0-rc.1 is a pre-release: it does not become "latest".
prerelease=false
case "$tag" in *-*) prerelease=true ;; esac

# Every release, drafts included: the tag lookup of the API does not see drafts. Only a lookup
# that succeeded may conclude that the release does not exist.
releases=$(gh api --paginate "repos/$repo/releases?per_page=100" \
  --jq '.[] | [.tag_name, .id, .draft, .author.login] | @tsv') ||
  fail "could not list the releases of $repo: nothing was created"
found=$(printf '%s\n' "$releases" | awk -F '\t' -v tag="$tag" '$1 == tag')
[ "$(printf '%s\n' "$found" | grep -c .)" -le 1 ] || fail "several releases use the tag $tag"

if [ -z "$found" ]; then
  echo "No release for $tag: creating it as a draft until its files are attached."
  set -- "$tag" --repo "$repo" --verify-tag --generate-notes --draft
  if [ "$prerelease" = true ]; then set -- "$@" --prerelease; fi
  gh release create "$@"
  assets=""
  publish=true
else
  id=$(printf '%s\n' "$found" | cut -f2)
  draft=$(printf '%s\n' "$found" | cut -f3)
  author=$(printf '%s\n' "$found" | cut -f4)
  echo "A release for $tag exists (draft: $draft, by $author): attaching what it lacks."
  assets=$(gh api --paginate "repos/$repo/releases/$id/assets?per_page=100" \
    --jq '.[] | [.name, .digest // ""] | @tsv') ||
    fail "could not list the files of the release $tag"
  # Only a draft this workflow made is published; the owner's draft stays theirs to publish.
  publish=false
  if [ "$draft" = true ] && [ "$author" = "$bot" ]; then publish=true; fi
fi

for file in "$dir"/*; do
  [ -f "$file" ] || fail "no files to attach in $dir"
  name=$(basename "$file")
  digest="sha256:$(sha256sum "$file" | cut -d ' ' -f 1)"
  # "+" and the digest when the release has the file, nothing when it does not.
  attached=$(printf '%s\n' "$assets" | awk -F '\t' -v name="$name" '$1 == name { print "+" $2 }')
  if [ -z "$attached" ]; then
    gh release upload "$tag" --repo "$repo" "$file"
  elif [ "$attached" = "+$digest" ]; then
    echo "$name is already attached, with the same content."
  else
    fail "$name is already attached to $tag with other content: remove it by hand to replace it"
  fi
done

if [ "$publish" = true ]; then
  gh release edit "$tag" --repo "$repo" --draft=false
elif [ "$prerelease" = true ]; then
  gh release edit "$tag" --repo "$repo" --prerelease
fi
echo "OK: the release $tag has its files."
