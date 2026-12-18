"""Real-time email alert service backed by Amazon SNS (with local test recorder)."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from botocore.exceptions import ClientError

from app.aws_clients import LocalStore

logger = logging.getLogger(__name__)


class NotificationService:
    """Publishes real-time booking confirmation and cancellation email alerts via Amazon SNS."""

    def __init__(
        self,
        backend: str,
        sns_client: Any = None,
        topic_arn: str = "",
        local_store: LocalStore | None = None,
    ) -> None:
        self.backend = backend
        self.sns_client = sns_client
        self.topic_arn = topic_arn.strip()
        self.local_store = local_store

    def ensure_email_subscription(self, email: str) -> dict[str, Any]:
        """Ensure the traveller's email is subscribed to the SNS topic with a per-user filter policy."""
        normalized = email.strip().lower()

        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                existing = self.local_store.data["sns_subscriptions"].get(normalized)
                if not existing:
                    existing = {
                        "email": normalized,
                        "subscription_arn": f"arn:aws:sns:local:000000000000:TravelBookingAlerts:{uuid.uuid4().hex[:8]}",
                        "status": "Confirmed (Local Mode)",
                        "filter_policy": {"recipient_email": [normalized]},
                    }
                    self.local_store.data["sns_subscriptions"][normalized] = existing
                    self.local_store.save()
                return dict(existing)

        if not self.topic_arn:
            return {
                "email": normalized,
                "status": "skipped",
                "detail": "SNS_TOPIC_ARN is not configured.",
            }

        try:
            existing = self._find_subscription(normalized)
            if existing:
                arn = existing["SubscriptionArn"]
                pending = arn in ("PendingConfirmation", "pending confirmation")
                return {
                    "email": normalized,
                    "subscription_arn": arn,
                    "status": "pending_confirmation" if pending else "confirmed",
                    "detail": (
                        "Check your inbox and click the AWS SNS confirmation link to activate email alerts."
                        if pending
                        else "Email alerts active via Amazon SNS."
                    ),
                }

            filter_policy = json.dumps({"recipient_email": [normalized]})
            resp = self.sns_client.subscribe(
                TopicArn=self.topic_arn,
                Protocol="email",
                Endpoint=normalized,
                Attributes={"FilterPolicy": filter_policy},
                ReturnSubscriptionArn=True,
            )
            arn = resp.get("SubscriptionArn", "pending confirmation")
            pending = arn in ("PendingConfirmation", "pending confirmation")
            return {
                "email": normalized,
                "subscription_arn": arn,
                "status": "pending_confirmation" if pending else "confirmed",
                "detail": "AWS SNS confirmation email sent. Please confirm it to receive real-time booking alerts.",
            }
        except ClientError as exc:
            logger.exception("Failed to subscribe %s to SNS topic %s", normalized, self.topic_arn)
            return {
                "email": normalized,
                "status": "error",
                "detail": str(exc),
            }

    def get_subscription_status(self, email: str) -> dict[str, Any]:
        """Check whether the user's email subscription on Amazon SNS is confirmed or pending."""
        normalized = email.strip().lower()
        if self.backend == "local":
            assert self.local_store is not None
            with self.local_store.lock:
                sub = self.local_store.data["sns_subscriptions"].get(normalized)
                if not sub:
                    return {"email": normalized, "status": "not_subscribed"}
                return dict(sub)

        if not self.topic_arn:
            return {"email": normalized, "status": "skipped", "detail": "SNS_TOPIC_ARN not configured."}

        try:
            existing = self._find_subscription(normalized)
            if not existing:
                return {
                    "email": normalized,
                    "status": "not_subscribed",
                    "detail": "No SNS email subscription found for this address.",
                }
            arn = existing["SubscriptionArn"]
            pending = arn in ("PendingConfirmation", "pending confirmation")
            return {
                "email": normalized,
                "subscription_arn": arn,
                "status": "pending_confirmation" if pending else "confirmed",
            }
        except ClientError as exc:
            logger.exception("Failed to check SNS subscription for %s", normalized)
            return {"email": normalized, "status": "error", "detail": str(exc)}

    def send_booking_confirmation(self, user: dict[str, Any], booking: dict[str, Any]) -> dict[str, Any]:
        """Publish a real-time booking confirmation alert via Amazon SNS."""
        subject = f"Booking Confirmed: {booking['booking_id']} ({booking['travel_type'].title()})"[:100]
        route_line = (
            f"Location: {booking['destination']}"
            if booking["travel_type"] == "hotel"
            else f"Route: {booking['origin']} -> {booking['destination']}"
        )
        message = (
            f"Hello {booking['traveller_name']},\n\n"
            f"Your {booking['travel_type']} booking has been CONFIRMED.\n\n"
            f"Booking ID: {booking['booking_id']}\n"
            f"Provider: {booking['provider']} - {booking['title']}\n"
            f"Class/Room: {booking.get('cabin_or_class', 'Standard')}\n"
            f"{route_line}\n"
            f"Date: {booking['departure_date']} ({booking['departure_time']} - {booking['arrival_time']})\n"
            f"Units Booked: {booking['units']}\n"
            f"Total Paid: {booking['currency']} {booking['total_price']:.2f}\n"
            f"Status: {booking['status']}\n\n"
            f"Thank you for booking with Unified Cloud Travel."
        )
        return self._publish(
            recipient_email=user["email"],
            event_type="BOOKING_CONFIRMED",
            subject=subject,
            message=message,
            booking_id=booking["booking_id"],
        )

    def send_booking_cancellation(self, user: dict[str, Any], booking: dict[str, Any]) -> dict[str, Any]:
        """Publish a real-time booking cancellation alert via Amazon SNS."""
        subject = f"Booking Cancelled: {booking['booking_id']} ({booking['travel_type'].title()})"[:100]
        route_line = (
            f"Location: {booking['destination']}"
            if booking["travel_type"] == "hotel"
            else f"Route: {booking['origin']} -> {booking['destination']}"
        )
        message = (
            f"Hello {booking['traveller_name']},\n\n"
            f"Your {booking['travel_type']} booking has been CANCELLED as requested.\n\n"
            f"Booking ID: {booking['booking_id']}\n"
            f"Provider: {booking['provider']} - {booking['title']}\n"
            f"{route_line}\n"
            f"Date: {booking['departure_date']}\n"
            f"Released Units: {booking['units']}\n"
            f"Refundable Amount: {booking['currency']} {booking['total_price']:.2f}\n"
            f"Status: {booking['status']}\n"
            f"Cancelled At: {booking.get('cancelled_at')}\n\n"
            f"If you did not request this cancellation, please contact support immediately."
        )
        return self._publish(
            recipient_email=user["email"],
            event_type="BOOKING_CANCELLED",
            subject=subject,
            message=message,
            booking_id=booking["booking_id"],
        )

    def list_local_notifications(self, email: str | None = None) -> list[dict[str, Any]]:
        """Return recorded notifications when running in local mode."""
        if self.backend != "local" or not self.local_store:
            return []
        with self.local_store.lock:
            items = list(self.local_store.data["sns_notifications"])
        if email:
            norm = email.strip().lower()
            items = [n for n in items if n["recipient_email"] == norm]
        return list(reversed(items))

    def _publish(
        self,
        recipient_email: str,
        event_type: str,
        subject: str,
        message: str,
        booking_id: str,
    ) -> dict[str, Any]:
        normalized = recipient_email.strip().lower()

        if self.backend == "local":
            assert self.local_store is not None
            record = {
                "message_id": f"local-sns-{uuid.uuid4().hex[:12]}",
                "recipient_email": normalized,
                "event_type": event_type,
                "booking_id": booking_id,
                "subject": subject,
                "message": message,
                "sent_at": datetime.now(timezone.utc).isoformat(),
                "status": "sent",
            }
            with self.local_store.lock:
                self.local_store.data["sns_notifications"].append(record)
                self.local_store.save()
            return record

        if not self.topic_arn:
            return {
                "status": "skipped",
                "detail": "SNS_TOPIC_ARN is not configured.",
            }

        try:
            response = self.sns_client.publish(
                TopicArn=self.topic_arn,
                Subject=subject,
                Message=message,
                MessageAttributes={
                    "recipient_email": {"DataType": "String", "StringValue": normalized},
                    "event_type": {"DataType": "String", "StringValue": event_type},
                },
            )
            return {
                "status": "sent",
                "message_id": response.get("MessageId"),
                "recipient_email": normalized,
                "event_type": event_type,
            }
        except ClientError as exc:
            logger.exception("Failed to publish %s SNS alert for booking %s", event_type, booking_id)
            return {
                "status": "error",
                "detail": str(exc),
                "recipient_email": normalized,
                "event_type": event_type,
            }

    def _find_subscription(self, email: str) -> dict[str, Any] | None:
        paginator = self.sns_client.get_paginator("list_subscriptions_by_topic")
        for page in paginator.paginate(TopicArn=self.topic_arn):
            for sub in page.get("Subscriptions", []):
                if sub.get("Protocol") == "email" and sub.get("Endpoint", "").lower() == email:
                    return sub
        return None
