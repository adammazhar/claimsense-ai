#!/usr/bin/env bash
# First boot of the pilot host (D-048). Run once by the CloudFormation user data, as root, after it
# clones the repo to /opt/claimsense/repo and writes /etc/claimsense/host.env.
#   - Docker and the pinned Compose plugin (checksum-verified)
#   - systemd: claimsense.service renders secrets from SSM and starts the stack at every boot;
#     claimsense-cw.timer publishes the error rate to CloudWatch every minute
# No SSH: the host is reached with SSM Session Manager only.
set -euo pipefail

COMPOSE_VERSION=v5.8.1
COMPOSE_SHA256=cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359
REPO=/opt/claimsense/repo
HOST=$REPO/deploy/aws/host

dnf install -y docker git
systemctl enable --now docker

plugin=/usr/local/lib/docker/cli-plugins/docker-compose
mkdir -p "$(dirname "$plugin")"
curl -fsSL -o "$plugin.download" \
  "https://github.com/docker/compose/releases/download/$COMPOSE_VERSION/docker-compose-linux-x86_64"
echo "$COMPOSE_SHA256  $plugin.download" | sha256sum -c -
install -m 0755 "$plugin.download" "$plugin" && rm -f "$plugin.download"
docker compose version

# The door runs as uid 1000 and writes the audit trail here; the seat registry is rendered here too.
install -d -o 1000 -g 1000 -m 0750 "$REPO/runtime"
install -d -m 0700 /var/lib/claimsense

install -m 0644 "$HOST/claimsense.service" /etc/systemd/system/claimsense.service
install -m 0644 "$HOST/claimsense-cw.service" /etc/systemd/system/claimsense-cw.service
install -m 0644 "$HOST/claimsense-cw.timer" /etc/systemd/system/claimsense-cw.timer
systemctl daemon-reload
systemctl enable claimsense.service claimsense-cw.timer
systemctl start claimsense.service
systemctl start claimsense-cw.timer
echo "bootstrap: done"
