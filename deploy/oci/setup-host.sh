#!/usr/bin/env sh
set -eu

: "${NAGARSUNO_DOMAIN:?set NAGARSUNO_DOMAIN}"
: "${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD}"
: "${MINIO_ROOT_PASSWORD:?set MINIO_ROOT_PASSWORD}"
: "${JWT_SECRET:?set JWT_SECRET}"

export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y --no-install-recommends ca-certificates curl git iptables iptables-persistent openssl

curl -fsSL https://get.docker.com | sh

# OCI images often include an iptables REJECT rule that blocks 80/443 on the host even when
# Security Lists allow it. Insert ACCEPT rules at the top and persist them.
iptables -I INPUT 1 -p tcp --dport 80 -j ACCEPT
iptables -I INPUT 1 -p tcp --dport 443 -j ACCEPT
iptables-save > /etc/iptables/rules.v4

mkdir -p /opt
git clone https://github.com/AryanJaiswal1003/nagarsuno.git /opt/nagarsuno

cd /opt/nagarsuno/deploy/oci

cat > .env <<EOF
NAGARSUNO_DOMAIN=${NAGARSUNO_DOMAIN}
POSTGRES_DB=${POSTGRES_DB-nagarsuno}
POSTGRES_USER=${POSTGRES_USER-nagarsuno}
POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
MINIO_ROOT_USER=${MINIO_ROOT_USER-nagarsuno}
MINIO_ROOT_PASSWORD=${MINIO_ROOT_PASSWORD}
JWT_SECRET=${JWT_SECRET}
CADDY_EMAIL=${CADDY_EMAIL-}
DEEPGRAM_API_KEY=${DEEPGRAM_API_KEY-}
WISPR_FLOW_API_KEY=${WISPR_FLOW_API_KEY-}
WISPR_FLOW_BASE_URL=${WISPR_FLOW_BASE_URL-https://platform-api.wisprflow.ai/api/v1/dash}
VOICE_TRANSCRIPTION_PROVIDER=${VOICE_TRANSCRIPTION_PROVIDER-}
SARVAM_API_KEY=${SARVAM_API_KEY-}
FOUNDRY_CHAT_ENDPOINT=${FOUNDRY_CHAT_ENDPOINT-}
FOUNDRY_CHAT_API_KEY=${FOUNDRY_CHAT_API_KEY-}
FOUNDRY_CHAT_MODEL=${FOUNDRY_CHAT_MODEL-}
FOUNDRY_VISION_MODEL=${FOUNDRY_VISION_MODEL-}
GEMINI_API_KEY=${GEMINI_API_KEY-}
GEMINI_VISION_MODEL=${GEMINI_VISION_MODEL-}
NAGARSUNO_ESCALATION_SUBMISSION_URL=${NAGARSUNO_ESCALATION_SUBMISSION_URL-}
NAGARSUNO_ESCALATION_SUBMISSION_TOKEN=${NAGARSUNO_ESCALATION_SUBMISSION_TOKEN-}
EOF

cat > /etc/systemd/system/nagarsuno.service << 'UNIT'
[Unit]
Description=NagarSuno (Docker Compose)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/opt/nagarsuno/deploy/oci
EnvironmentFile=/opt/nagarsuno/deploy/oci/.env
ExecStart=/usr/bin/docker compose -f docker-compose.oci.yml up -d --remove-orphans
ExecStop=/usr/bin/docker compose -f docker-compose.oci.yml down
TimeoutStartSec=0

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now nagarsuno.service
systemctl status nagarsuno.service --no-pager
