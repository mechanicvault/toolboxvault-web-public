#!/bin/sh
# Server-side deploy builder for Toolbox Vault.
#
# Invoked DETACHED by the GitHub Actions Deploy workflow (Ryan's call,
# 2026-11-25): the runner syncs the code, syncs the provider secrets,
# then starts this script in the background and disconnects. The build
# therefore costs ~1-2 Actions minutes instead of the 10-20 the runner
# used to burn sitting connected for the whole server-side build.
#
# Safety properties (unchanged from the attached era):
#  - Builds serialize under flock: two handoffs can never build at
#    once (the 2026-10-24 overlap lesson — an older run finishing
#    last once silently reverted the server tree).
#  - Workflow runs stay serialized by the workflow's concurrency
#    group, so the synced tree only ever advances to newer code.
#  - Every build logs start/finish + exit code per commit to
#    /var/log/tbv-deploy.log (outside the rsynced tree, so a sync
#    can never delete the record).
#
# Usage: deploy.sh <git-sha-being-deployed>
set -u

SHA="${1:-unknown}"
LOG=/var/log/tbv-deploy.log

cd /opt/toolbox-vault/app || exit 1

echo "=== deploy $SHA started $(date -u +%FT%TZ)" >> "$LOG"
flock -w 3600 /tmp/tbv-deploy.lock docker compose up --build -d >> "$LOG" 2>&1
rc=$?
docker compose ps >> "$LOG" 2>&1
echo "=== deploy $SHA finished rc=$rc $(date -u +%FT%TZ)" >> "$LOG"
exit $rc
