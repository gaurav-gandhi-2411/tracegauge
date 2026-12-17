#!/usr/bin/env bash
# Copyright 2026 Gaurav Gandhi
# SPDX-License-Identifier: Apache-2.0
#
# scripts/ci_alert_issue.sh -- keep ONE open GitHub issue per scheduled check, labelled LABEL.
#
#   ci_alert_issue.sh open  LABEL TITLE BODY_FILE   # failure: open the issue, or comment on it
#   ci_alert_issue.sh close LABEL                   # green run: comment and close it, if open
#
# Why an assignee: a scheduled workflow that only fails is emailed to whoever last edited the
# cron line, and an issue opened by github-actions[bot] notifies only people WATCHING the repo.
# The price-freshness check was red for five weeks (2026-11-16 .. 2026-12-15) with nobody
# noticing. Assigning the issue to the repository owner makes it a "participating" notification
# (web + email, per the owner's notification settings) whether or not they watch the repo.
# Override the assignee with ALERT_ASSIGNEE.
#
# Needs: gh, GH_TOKEN with issues: write, GITHUB_REPOSITORY, GITHUB_REPOSITORY_OWNER.
set -euo pipefail

mode=${1:?usage: ci_alert_issue.sh open|close LABEL [TITLE BODY_FILE]}
label=${2:?label required}
repo=${GITHUB_REPOSITORY:?GITHUB_REPOSITORY not set}
assignee=${ALERT_ASSIGNEE:-${GITHUB_REPOSITORY_OWNER:?GITHUB_REPOSITORY_OWNER not set}}
run_url="${GITHUB_SERVER_URL:-https://github.com}/${repo}/actions/runs/${GITHUB_RUN_ID:-unknown}"

open_issue() {
  # A missing label makes `gh issue list --label` fail; "no open issue" must stay distinguishable
  # from "could not list", so create the label first rather than swallowing list errors.
  gh label create "$label" --repo "$repo" --color D93F0B --force \
    --description "Opened and closed automatically by a scheduled check" >/dev/null
  gh issue list --repo "$repo" --label "$label" --state open --json number \
    --jq '.[0].number // empty'
}

case "$mode" in
  open)
    title=${3:?title required}
    body_file=${4:?body file required}
    number=$(open_issue)
    if [ -n "$number" ]; then
      gh issue comment "$number" --repo "$repo" --body-file "$body_file"
      gh issue edit "$number" --repo "$repo" --add-assignee "$assignee" >/dev/null
      echo "Updated issue #$number"
    else
      gh issue create --repo "$repo" --title "$title" --label "$label" \
        --assignee "$assignee" --body-file "$body_file"
    fi
    ;;
  close)
    number=$(open_issue)
    if [ -n "$number" ]; then
      gh issue comment "$number" --repo "$repo" \
        --body "Green again on $run_url -- closing. A new failure reopens tracking automatically."
      gh issue close "$number" --repo "$repo"
    else
      echo "No open '$label' issue."
    fi
    ;;
  *)
    echo "unknown mode: $mode" >&2
    exit 2
    ;;
esac
