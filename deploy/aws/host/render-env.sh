#!/usr/bin/env bash
# Render the pilot's settings and secrets from SSM Parameter Store (D-048). Run as root, at every boot
# and before every deploy or brain switch. Nothing here is in the repo or the image.
#
#   /run/claimsense/env          tmpfs (cleared at power-off), mode 0600, root only: compose reads it
#   $REPO/runtime/seats.json     the seat registry: SHA-256 hashes of the tokens, never a token
#
# Parameters (us-east-1, written by deploy/aws/aws_up.ps1 and the other aws_*.ps1 scripts):
#   /claimsense/release          the image, by digest
#   /claimsense/brain            mock | openai
#   /claimsense/daily-cap        recommendations per seat per UTC day
#   /claimsense/seats            the seat registry JSON (SecureString)
#   /claimsense/openai-api-key   the OpenAI key (SecureString); only rendered when the brain is openai
set -euo pipefail
umask 077

REPO=/opt/claimsense/repo
# shellcheck disable=SC1091
source /etc/claimsense/host.env   # AWS_DEFAULT_REGION, PUBLIC_IP: written by the user data

param() { aws ssm get-parameter --name "$1" --with-decryption --query Parameter.Value --output text; }

release=$(param /claimsense/release)
brain=$(param /claimsense/brain)
cap=$(param /claimsense/daily-cap)
case "$brain" in mock|openai) ;; *) echo "render-env: /claimsense/brain must be mock or openai" >&2; exit 1 ;; esac
case "$release" in *@sha256:*) ;; *) echo "render-env: /claimsense/release must be an image by digest" >&2; exit 1 ;; esac

key=""
if [ "$brain" = openai ]; then key=$(param /claimsense/openai-api-key); fi

grafana_password=""
if [ -f /run/claimsense/env ]; then grafana_password=$(sed -n 's/^GRAFANA_ADMIN_PASSWORD=//p' /run/claimsense/env); fi
[ -n "$grafana_password" ] || grafana_password=$(head -c 24 /dev/urandom | base64 | tr -d '/+=')

mkdir -p /run/claimsense
chmod 0700 /run/claimsense
tmp=$(mktemp /run/claimsense/env.XXXXXX)
{
  echo "CLAIMSENSE_IMAGE=$release"
  echo "BRAIN=$brain"
  echo "OPENAI_API_KEY=$key"
  echo "DOOR_DAILY_CAP=$cap"
  echo "SITE_ADDRESS=${PUBLIC_IP//./-}.sslip.io"
  echo "GRAFANA_ADMIN_PASSWORD=$grafana_password"
} > "$tmp"
chmod 0600 "$tmp"
mv -f "$tmp" /run/claimsense/env

seats=$(mktemp "$REPO/runtime/seats.json.XXXXXX")
param /claimsense/seats > "$seats"
chown 1000:1000 "$seats"
chmod 0640 "$seats"
mv -f "$seats" "$REPO/runtime/seats.json"
echo "render-env: release ${release##*@}, brain $brain, cap $cap/seat/day, site ${PUBLIC_IP//./-}.sslip.io"
