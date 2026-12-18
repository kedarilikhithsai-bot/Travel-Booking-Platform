"""Idempotent AWS provisioning helper for DynamoDB tables, SNS topic, and EC2 IAM role.

Run this with an administrator AWS CLI profile/session when setting up outside CloudFormation:
    python scripts/setup_aws_resources.py --region us-east-1
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError


def ensure_table(
    ddb_client: Any,
    table_name: str,
    key_schema: list[dict[str, str]],
    attribute_definitions: list[dict[str, str]],
    gsis: list[dict[str, Any]],
) -> str:
    try:
        resp = ddb_client.describe_table(TableName=table_name)
        print(f"[OK] DynamoDB table already exists: {table_name}")
        return resp["Table"]["TableArn"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise

    print(f"[+] Creating DynamoDB table: {table_name} ...")
    resp = ddb_client.create_table(
        TableName=table_name,
        KeySchema=key_schema,
        AttributeDefinitions=attribute_definitions,
        GlobalSecondaryIndexes=gsis,
        BillingMode="PAY_PER_REQUEST",
        SSESpecification={"Enabled": True},
    )
    waiter = ddb_client.get_waiter("table_exists")
    waiter.wait(TableName=table_name)
    ddb_client.update_continuous_backups(
        TableName=table_name,
        PointInTimeRecoverySpecification={"PointInTimeRecoveryEnabled": True},
    )
    print(f"[OK] DynamoDB table ready (PITR enabled): {table_name}")
    return resp["TableDescription"]["TableArn"]


def ensure_sns_topic(sns_client: Any, topic_name: str) -> str:
    resp = sns_client.create_topic(
        Name=topic_name,
        Attributes={"DisplayName": "CloudVoyage Travel Alerts"},
    )
    topic_arn = resp["TopicArn"]
    print(f"[OK] SNS Topic ready: {topic_arn}")
    return topic_arn


def ensure_iam_role_and_profile(
    iam_client: Any,
    role_name: str,
    profile_name: str,
    table_arns: list[str],
    topic_arn: str,
) -> str:
    trust_policy_path = Path(__file__).resolve().parent.parent / "infra" / "ec2-trust-policy.json"
    trust_policy = trust_policy_path.read_text(encoding="utf-8")

    try:
        role_resp = iam_client.get_role(RoleName=role_name)
        role_arn = role_resp["Role"]["Arn"]
        print(f"[OK] IAM Role already exists: {role_arn}")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "NoSuchEntity":
            raise
        role_resp = iam_client.create_role(
            RoleName=role_name,
            AssumeRolePolicyDocument=trust_policy,
            Description="Least-privilege IAM role for CloudVoyage EC2 application instances.",
        )
        role_arn = role_resp["Role"]["Arn"]
        print(f"[+] Created IAM Role: {role_arn}")

    # Scoped least-privilege inline policy
    ddb_resources: list[str] = []
    for arn in table_arns:
        ddb_resources.append(arn)
        ddb_resources.append(f"{arn}/index/*")

    policy_doc = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "DynamoDBLeastPrivilegeAccess",
                "Effect": "Allow",
                "Action": [
                    "dynamodb:GetItem",
                    "dynamodb:PutItem",
                    "dynamodb:UpdateItem",
                    "dynamodb:Query",
                    "dynamodb:Scan",
                    "dynamodb:BatchWriteItem",
                    "dynamodb:ConditionCheckItem",
                ],
                "Resource": ddb_resources,
            },
            {
                "Sid": "SNSBookingAlertsAccess",
                "Effect": "Allow",
                "Action": [
                    "sns:Publish",
                    "sns:Subscribe",
                    "sns:ListSubscriptionsByTopic",
                    "sns:GetSubscriptionAttributes",
                    "sns:SetSubscriptionAttributes",
                ],
                "Resource": topic_arn,
            },
        ],
    }

    iam_client.put_role_policy(
        RoleName=role_name,
        PolicyName="TravelBookingLeastPrivilegePolicy",
        PolicyDocument=json.dumps(policy_doc),
    )
    print(f"[OK] Attached least-privilege inline policy to {role_name}")

    try:
        profile_resp = iam_client.get_instance_profile(InstanceProfileName=profile_name)
        profile_arn = profile_resp["InstanceProfile"]["Arn"]
        roles = [r["RoleName"] for r in profile_resp["InstanceProfile"]["Roles"]]
        if role_name not in roles:
            iam_client.add_role_to_instance_profile(
                InstanceProfileName=profile_name,
                RoleName=role_name,
            )
        print(f"[OK] IAM Instance Profile ready: {profile_arn}")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "NoSuchEntity":
            raise
        profile_resp = iam_client.create_instance_profile(InstanceProfileName=profile_name)
        iam_client.add_role_to_instance_profile(
            InstanceProfileName=profile_name,
            RoleName=role_name,
        )
        profile_arn = profile_resp["InstanceProfile"]["Arn"]
        print(f"[+] Created IAM Instance Profile: {profile_arn}")

    return profile_arn


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision AWS DynamoDB, SNS, and IAM resources.")
    parser.add_argument("--region", default="us-east-1", help="AWS region (default: us-east-1)")
    parser.add_argument("--users-table", default="TravelUsers")
    parser.add_argument("--listings-table", default="TravelListings")
    parser.add_argument("--bookings-table", default="TravelBookings")
    parser.add_argument("--sns-topic", default="TravelBookingAlerts")
    parser.add_argument("--role-name", default="TravelAppEC2Role")
    parser.add_argument("--profile-name", default="TravelAppEC2InstanceProfile")
    args = parser.parse_args()

    session = boto3.session.Session(region_name=args.region)
    ddb = session.client("dynamodb")
    sns = session.client("sns")
    iam = session.client("iam")

    users_arn = ensure_table(
        ddb,
        args.users_table,
        key_schema=[{"AttributeName": "user_id", "KeyType": "HASH"}],
        attribute_definitions=[
            {"AttributeName": "user_id", "AttributeType": "S"},
            {"AttributeName": "email", "AttributeType": "S"},
        ],
        gsis=[
            {
                "IndexName": "EmailIndex",
                "KeySchema": [{"AttributeName": "email", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )

    listings_arn = ensure_table(
        ddb,
        args.listings_table,
        key_schema=[{"AttributeName": "listing_id", "KeyType": "HASH"}],
        attribute_definitions=[
            {"AttributeName": "listing_id", "AttributeType": "S"},
            {"AttributeName": "travel_type", "AttributeType": "S"},
            {"AttributeName": "departure_date", "AttributeType": "S"},
        ],
        gsis=[
            {
                "IndexName": "TypeDateIndex",
                "KeySchema": [
                    {"AttributeName": "travel_type", "KeyType": "HASH"},
                    {"AttributeName": "departure_date", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )

    bookings_arn = ensure_table(
        ddb,
        args.bookings_table,
        key_schema=[{"AttributeName": "booking_id", "KeyType": "HASH"}],
        attribute_definitions=[
            {"AttributeName": "booking_id", "AttributeType": "S"},
            {"AttributeName": "user_id", "AttributeType": "S"},
            {"AttributeName": "created_at", "AttributeType": "S"},
        ],
        gsis=[
            {
                "IndexName": "UserBookingsIndex",
                "KeySchema": [
                    {"AttributeName": "user_id", "KeyType": "HASH"},
                    {"AttributeName": "created_at", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )

    topic_arn = ensure_sns_topic(sns, args.sns_topic)
    profile_arn = ensure_iam_role_and_profile(
        iam,
        role_name=args.role_name,
        profile_name=args.profile_name,
        table_arns=[users_arn, listings_arn, bookings_arn],
        topic_arn=topic_arn,
    )

    print("\n--- Configuration Summary for /etc/travel-booking.env ---")
    print(f"AWS_REGION={args.region}")
    print(f"DYNAMODB_USERS_TABLE={args.users_table}")
    print(f"DYNAMODB_LISTINGS_TABLE={args.listings_table}")
    print(f"DYNAMODB_BOOKINGS_TABLE={args.bookings_table}")
    print(f"SNS_TOPIC_ARN={topic_arn}")
    print(f"EC2 Instance Profile ARN: {profile_arn}")


if __name__ == "__main__":
    main()
