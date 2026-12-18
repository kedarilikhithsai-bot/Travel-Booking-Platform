#!/bin/bash
# Deploy or update CloudVoyage on an Amazon Linux 2023 EC2 instance.
set -euo pipefail

APP_DIR="/opt/travel-booking"

cd "$APP_DIR"
git pull --ff-only || true
.venv/bin/pip install -r requirements.txt
sudo systemctl restart travel-booking
sudo systemctl reload nginx
sudo systemctl status travel-booking --no-pager
