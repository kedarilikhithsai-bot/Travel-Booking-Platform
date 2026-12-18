#!/bin/bash
# Standalone Amazon Linux 2023 EC2 Bootstrap Script
# Run as root / EC2 User Data after copying the project to /opt/travel-booking

set -euo pipefail

APP_DIR="/opt/travel-booking"
ENV_FILE="/etc/travel-booking.env"

dnf update -y
dnf install -y python3 python3-pip nginx

if [ ! -f "$ENV_FILE" ]; then
  JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
  cat <<EOF > "$ENV_FILE"
STORAGE_BACKEND=aws
APP_ENV=production
HOST=127.0.0.1
PORT=8000
AWS_REGION=us-east-1
DYNAMODB_USERS_TABLE=TravelUsers
DYNAMODB_LISTINGS_TABLE=TravelListings
DYNAMODB_BOOKINGS_TABLE=TravelBookings
SNS_TOPIC_ARN=REPLACE_WITH_YOUR_SNS_TOPIC_ARN
JWT_SECRET_KEY=${JWT_SECRET}
JWT_EXPIRY_HOURS=24
EOF
  chmod 600 "$ENV_FILE"
fi

chown -R ec2-user:ec2-user "$APP_DIR"
cd "$APP_DIR"
sudo -u ec2-user python3 -m venv .venv
sudo -u ec2-user .venv/bin/pip install --upgrade pip
sudo -u ec2-user .venv/bin/pip install -r requirements.txt

cp "${APP_DIR}/infra/nginx-travel.conf" /etc/nginx/conf.d/travel-booking.conf
rm -f /etc/nginx/conf.d/default.conf || true
cp "${APP_DIR}/infra/travel-booking.service" /etc/systemd/system/travel-booking.service

systemctl daemon-reload
systemctl enable --now travel-booking
systemctl enable --now nginx

echo "CloudVoyage deployed. Check status with: systemctl status travel-booking"
