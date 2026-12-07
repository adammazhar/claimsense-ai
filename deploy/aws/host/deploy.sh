#!/usr/bin/env bash
# Start or update the pilot stack (D-048), as root: render settings from SSM, update the repo's config
# to /claimsense/git-ref, pull the pinned image and bring every service up. Idempotent; run at boot by
# claimsense.service and on demand by deploy/aws/aws_deploy.ps1 and aws_set_brain.ps1 (through SSM).
#
#   deploy.sh            render, pull, up
#   deploy.sh --no-git   leave the repo checkout as it is (the brain switch)
set -euo pipefail

REPO=/opt/claimsense/repo
cd "$REPO"
# shellcheck disable=SC1091
source /etc/claimsense/host.env

if [ "${1:-}" != "--no-git" ]; then
  ref=$(aws ssm get-parameter --name /claimsense/git-ref --query Parameter.Value --output text 2>/dev/null || echo main)
  git fetch --quiet origin
  git checkout --quiet --detach "origin/$ref" 2>/dev/null || git checkout --quiet --detach "$ref"
  echo "deploy: config at $(git rev-parse --short HEAD) ($ref)"
fi

/bin/bash "$REPO/deploy/aws/host/render-env.sh"

# Keep the host's systemd units in step with the repo (the bootstrap installed the first copies). Only the
# publisher timer is restarted here: claimsense.service may be the caller.
changed=0
for unit in claimsense.service claimsense-cw.service claimsense-cw.timer; do
  if ! cmp -s "$REPO/deploy/aws/host/$unit" "/etc/systemd/system/$unit"; then
    install -m 0644 "$REPO/deploy/aws/host/$unit" "/etc/systemd/system/$unit"
    changed=1
    echo "deploy: updated $unit"
  fi
done
if [ "$changed" = 1 ]; then
  systemctl daemon-reload
  systemctl restart claimsense-cw.timer
fi
compose=(docker compose --env-file /run/claimsense/env -f docker-compose.yml -f deploy/compose.release.yml
         -f deploy/aws/compose.cloud.yml --profile ops)
"${compose[@]}" pull --quiet
"${compose[@]}" up -d --no-build --remove-orphans --wait --wait-timeout 300
"${compose[@]}" ps --format '{{.Service}}\t{{.Status}}'
echo "deploy: running $(sed -n 's/^CLAIMSENSE_IMAGE=//p' /run/claimsense/env)"
