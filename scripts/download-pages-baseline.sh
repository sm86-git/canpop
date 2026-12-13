#!/usr/bin/env bash
# Select a baseline using completed deployment jobs, including successful reruns.
set -euo pipefail

repo=${1:?Pass owner/repo}
target=${2:?Pass an empty output directory}
current_run=${3:-0}
current_attempt=${4:-0}

runs=$(gh api --paginate "repos/$repo/actions/workflows/deploy-pages.yml/runs?branch=main&per_page=100" \
  --jq '.workflow_runs[] | [.id, .head_sha, .updated_at] | @tsv')
selected=
while IFS=$'\t' read -r id sha updated; do
  [[ -n "$id" ]] || continue
  [[ -z "$selected" || "$updated" > "$selected" ]] || continue
  deployments=$(gh api --paginate "repos/$repo/actions/runs/$id/jobs?filter=all&per_page=100" \
    --jq '.jobs[] | select(.name == "deploy" and .conclusion == "success") |
          [.completed_at, .run_attempt] | @tsv')
  while IFS=$'\t' read -r completed attempt; do
    [[ -n "$completed" ]] || continue
    if [[ "$id" == "$current_run" ]] && (( attempt >= current_attempt )); then
      continue
    fi
    if [[ -z "$selected" || "$completed" > "$selected" ]]; then
      selected=$completed
      baseline_run=$id
      baseline_sha=$sha
      deploy_attempt=$attempt
    fi
  done <<< "$deployments"
done <<< "$runs"

if [[ -z "$selected" ]]; then
  if [[ "${CANPOP_FIRST_RELEASE:-false}" == "true" ]]; then
    printf '%s\n' 'No successful Pages deployment was found. Starting a first-release baseline.'
    exit 0
  fi
  printf '%s\n' 'No successful Pages deployment was found. A first release requires explicit bootstrap.' >&2
  exit 1
fi

# Each deploy attempt gets its own retained bundle. The legacy artifact is
# supported for the first comparison after upgrading the workflow.
# Fail closed if the latest deployment's artifact is missing or expired (never silently fall back to an older run).
name="canpop-release-$baseline_sha-$baseline_run-$deploy_attempt"
live_names=$(gh api --paginate "repos/$repo/actions/runs/$baseline_run/artifacts?per_page=100" \
  --jq '.artifacts[] | select(.expired == false) | .name')
if grep -Fxq "$name" <<< "$live_names"; then
  gh run download "$baseline_run" --repo "$repo" --name "$name" --dir "$target"
  (cd "$target" && shasum -a 256 -c site.tar.sha256)
  archive="$target/site.tar"
elif grep -Fxq "github-pages" <<< "$live_names"; then
  gh run download "$baseline_run" --repo "$repo" --name github-pages --dir "$target"
  archive="$target/artifact.tar"
else
  if [[ "${CANPOP_FIRST_RELEASE:-false}" == "true" ]]; then
    printf 'Latest Pages deployment run %s has no unexpired artifact. Starting a fresh baseline via explicit first_release.\n' "$baseline_run"
    exit 0
  fi
  printf 'Latest Pages deployment run %s has no unexpired baseline artifact. Recover the original bundle or dispatch with first_release=true.\n' "$baseline_run" >&2
  exit 1
fi
mkdir "$target/site"
tar -xf "$archive" -C "$target/site"
test -s "$target/site/data/manifest.json"
test -s "$target/site/data/balance.json"
printf 'Using successful Pages run %s (%s), attempt %s\n' "$baseline_run" "$baseline_sha" "$deploy_attempt"
