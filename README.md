# CloudVoyage — Unified AWS Travel Booking Platform

CloudVoyage is a cloud-native web platform where travellers can **register, search, book, and cancel** **flights, trains, buses, and hotels** in one unified interface—with atomic booking storage in **Amazon DynamoDB**, real-time email confirmation and cancellation alerts via **Amazon SNS**, least-privilege **IAM** access control, and auto-scaled hosting on **Amazon EC2**.

---

## Architecture Overview

```
Traveller Browser
       │ HTTPS / HTTP
       ▼
Application Load Balancer (ALB)  ──► Health check: GET /health
       │
       ▼
EC2 Auto Scaling Group (Amazon Linux 2023 + Nginx + Gunicorn Flask App)
  │   • Enforces IMDSv2 (HttpTokens: required)
  │   • Uses IAM Instance Profile (zero hardcoded AWS credentials)
  │   • Scales automatically on CPU utilization
  │
  ├──► Amazon DynamoDB (PAY_PER_REQUEST + SSE + Point-in-Time Recovery)
  │      ├── TravelUsers    (PK: user_id | GSI: EmailIndex)
  │      ├── TravelListings (PK: listing_id | GSI: TypeDateIndex)
  │      └── TravelBookings (PK: booking_id | GSI: UserBookingsIndex)
  │      • Uses TransactWriteItems so seat/room decrements & booking writes are atomic
  │
  └──► Amazon SNS (Topic: TravelBookingAlerts)
         • Subscribes each traveller's email with a per-user FilterPolicy
         • Sends instant confirmation & cancellation email alerts
```

---

## Key Features

1. **Unified Multi-Modal Search**: Filter across `flight`, `train`, `bus`, and `hotel` listings by origin, destination/city, travel date, required seats/rooms, and maximum price.
2. **Atomic Bookings & Cancellations**: Uses DynamoDB `TransactWriteItems` with `ConditionExpression` checks (`available_units >= :qty`) to prevent overselling under concurrent traffic, and atomically restores inventory on cancellation.
3. **Real-Time Email Alerts via Amazon SNS**:
   - Subscribes registered users to `TravelBookingAlerts` with an SNS `FilterPolicy` (`{"recipient_email": ["user@example.com"]}`) so each traveller only receives alerts for their own bookings.
   - Publishes `BOOKING_CONFIRMED` and `BOOKING_CANCELLED` email notifications immediately after each DynamoDB transaction succeeds.
4. **Security & IAM Least Privilege**:
   - Passwords hashed with `PBKDF2-HMAC-SHA256` (260,000 iterations, random 16-byte salt).
   - Stateless `HS256` JWT authentication (`Authorization: Bearer <token>`) with per-user ownership checks on booking retrieval and cancellation.
   - EC2 instances assume `TravelAppEC2Role` via IMDSv2 (`HttpTokens: required`) with permissions scoped strictly to the three DynamoDB tables (and their indexes) and the `TravelBookingAlerts` SNS topic.
5. **Local Demo Mode**: Run and test the entire app locally (`--local`) without an AWS account before deploying.

---

## Project Structure

```text
travel-booking-platform/
├── app/
│   ├── __init__.py              # Flask app factory & /health endpoint
│   ├── config.py                # Environment configuration loader
│   ├── auth.py                  # PBKDF2 hashing, JWT tokens, @require_auth
│   ├── aws_clients.py           # Boto3 IAM-backed clients & LocalStore fallback
│   ├── repositories.py          # DynamoDB Users, Listings, Bookings repositories
│   ├── notifications.py         # Amazon SNS email subscription & alert publisher
│   ├── routes/
│   │   ├── auth_routes.py       # /api/auth/*
│   │   ├── search_routes.py     # /api/listings/*
│   │   └── booking_routes.py    # /api/bookings/*
│   ├── static/                  # CSS & frontend SPA JavaScript
│   └── templates/index.html     # Unified portal UI
├── infra/
│   ├── cloudformation.yaml      # Full AWS stack (DynamoDB, SNS, IAM, ALB, ASG)
│   ├── iam-ec2-policy.json      # Least-privilege IAM policy document
│   ├── ec2-trust-policy.json    # EC2 assume-role trust policy
│   ├── nginx-travel.conf        # Nginx reverse proxy (port 80 -> 127.0.0.1:8000)
│   ├── travel-booking.service   # systemd unit for Gunicorn
│   └── user-data.sh             # Standalone EC2 bootstrap script
├── scripts/
│   ├── setup_aws_resources.py   # Idempotent boto3 resource creator
│   ├── seed_data.py             # Seeds flights, trains, buses, and hotels
│   └── deploy_ec2.sh            # EC2 update/restart helper
├── tests/                       # Pytest test suite
├── requirements.txt
├── .env.example
└── run.py
```

---

## Quick Start (Local Mode)

1. **Create a virtual environment & install dependencies**:
   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS:        source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. **Run the server in local mode**:
   ```bash
   python run.py --local
   ```
   Open `http://127.0.0.1:8000` in your browser.
   In local mode, curated flights, trains, buses, and hotels are pre-seeded automatically, and an **SNS Alert Log** tab lets you inspect the exact confirmation and cancellation emails generated.
3. **Run the automated test suite**:
   ```bash
   pytest -v
   ```

---

## Deploying to AWS (EC2 + DynamoDB + SNS + IAM)

### Option A: Automated Full Stack via AWS CloudFormation (Recommended)

1. **Deploy the CloudFormation stack** (`infra/cloudformation.yaml`), which provisions the 3 DynamoDB tables, SNS topic, least-privilege IAM Role/Instance Profile, Security Groups, Application Load Balancer, and Auto Scaling Group:
   ```bash
   aws cloudformation deploy \
     --template-file infra/cloudformation.yaml \
     --stack-name cloudvoyage-prod \
     --capabilities CAPABILITY_NAMED_IAM \
     --parameter-overrides \
       VpcId=vpc-xxxxxxxx \
       SubnetIds=subnet-aaaaaaa,subnet-bbbbbbb \
       JwtSecretKey="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" \
       AppRepoUrl="https://github.com/your-org/travel-booking-platform.git"
   ```
2. **Seed sample travel inventory into DynamoDB**:
   ```bash
   python scripts/seed_data.py --backend aws --region us-east-1
   ```
3. **Open the `ApplicationURL` output** from CloudFormation in your browser.
   > **Note on Amazon SNS Emails**: When a user registers on AWS, Amazon SNS sends an initial *"AWS Notification - Subscription Confirmation"* email to their inbox. Once the user clicks **Confirm subscription**, all booking confirmation and cancellation emails arrive in real time.

### Option B: Standalone EC2 + `setup_aws_resources.py`

1. Provision DynamoDB tables, SNS topic, and the `TravelAppEC2InstanceProfile` IAM role:
   ```bash
   python scripts/setup_aws_resources.py --region us-east-1
   ```
2. Seed DynamoDB listings:
   ```bash
   python scripts/seed_data.py --backend aws --region us-east-1
   ```
3. Launch an **Amazon Linux 2023** EC2 instance with:
   - **IAM Instance Profile**: `TravelAppEC2InstanceProfile`
   - **IMDSv2**: Required (`HttpTokens = required`)
   - **Security Group**: Inbound HTTP (80) / HTTPS (443)
4. Copy the project to `/opt/travel-booking`, set `SNS_TOPIC_ARN` in `/etc/travel-booking.env`, and run `sudo bash /opt/travel-booking/infra/user-data.sh`.

---

## REST API Reference

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | ALB health check (`{"status": "healthy"}`) |
| `POST` | `/api/auth/register` | Public | Register traveller, issue JWT, subscribe email to SNS |
| `POST` | `/api/auth/login` | Public | Authenticate traveller and issue JWT |
| `GET` | `/api/auth/me` | Bearer | Return profile & SNS email subscription status |
| `POST` | `/api/auth/notifications/subscribe` | Bearer | Subscribe / check SNS email confirmation status |
| `GET` | `/api/listings/search` | Public | Search `flight`, `train`, `bus`, `hotel` (or `all`) |
| `GET` | `/api/listings/<listing_id>` | Public | Retrieve details for one listing |
| `GET` | `/api/bookings` | Bearer | List current user's bookings (newest first) |
| `POST` | `/api/bookings` | Bearer | Atomically reserve units & send SNS confirmation email |
| `GET` | `/api/bookings/<booking_id>` | Bearer | Retrieve one booking (owner-only) |
| `POST` | `/api/bookings/<booking_id>/cancel` | Bearer | Atomically cancel, restore units & send SNS cancellation email |
