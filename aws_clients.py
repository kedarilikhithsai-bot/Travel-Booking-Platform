"""AWS client factories (using EC2 IAM Instance Role credentials) and local storage backend."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config as BotoConfig


def get_aws_clients(region_name: str) -> dict[str, Any]:
    """Create boto3 DynamoDB and SNS clients using the default IAM credential chain.

    On EC2, boto3 automatically retrieves temporary STS credentials from the
    attached IAM Instance Profile via IMDSv2 without any static API keys.
    """
    boto_cfg = BotoConfig(
        region_name=region_name,
        retries={"max_attempts": 5, "mode": "standard"},
        connect_timeout=5,
        read_timeout=10,
    )
    session = boto3.session.Session(region_name=region_name)
    return {
        "dynamodb_resource": session.resource("dynamodb", config=boto_cfg),
        "dynamodb_client": session.client("dynamodb", config=boto_cfg),
        "sns_client": session.client("sns", config=boto_cfg),
    }


def default_seed_listings() -> list[dict[str, Any]]:
    """Return curated sample listings across flights, trains, buses, and hotels."""
    return [
        # Flights
        {
            "listing_id": "FLT-AI-101",
            "travel_type": "flight",
            "provider": "SkyJet Airways",
            "title": "SkyJet SJ-101 Non-Stop",
            "origin": "New York",
            "destination": "London",
            "departure_date": "2026-12-22",
            "departure_time": "18:30",
            "arrival_time": "06:45+1",
            "duration": "7h 15m",
            "price": 45900.0,
            "currency": "INR",
            "total_capacity": 40,
            "available_units": 40,
            "amenities": ["Wi-Fi", "23kg Baggage", "In-flight Meal"],
            "cabin_or_class": "Economy Flex",
        },
        {
            "listing_id": "FLT-DL-204",
            "travel_type": "flight",
            "provider": "AeroLine Express",
            "title": "AeroLine AL-204 Morning",
            "origin": "San Francisco",
            "destination": "Seattle",
            "departure_date": "2026-12-22",
            "departure_time": "08:15",
            "arrival_time": "10:30",
            "duration": "2h 15m",
            "price": 13990.0,
            "currency": "INR",
            "total_capacity": 32,
            "available_units": 32,
            "amenities": ["Carry-on", "USB Power", "Refreshments"],
            "cabin_or_class": "Main Cabin",
        },
        {
            "listing_id": "FLT-IN-508",
            "travel_type": "flight",
            "provider": "Vistara Cloud",
            "title": "Vistara VC-508 Direct",
            "origin": "Bengaluru",
            "destination": "Mumbai",
            "departure_date": "2026-12-23",
            "departure_time": "09:40",
            "arrival_time": "11:25",
            "duration": "1h 45m",
            "price": 6499.0,
            "currency": "INR",
            "total_capacity": 50,
            "available_units": 50,
            "amenities": ["15kg Check-in", "Hot Meal", "Priority Boarding"],
            "cabin_or_class": "Economy",
        },
        # Trains
        {
            "listing_id": "TRN-AM-301",
            "travel_type": "train",
            "provider": "Acela High-Speed",
            "title": "Acela Express 2154",
            "origin": "New York",
            "destination": "Boston",
            "departure_date": "2026-12-22",
            "departure_time": "10:00",
            "arrival_time": "13:42",
            "duration": "3h 42m",
            "price": 9490.0,
            "currency": "INR",
            "total_capacity": 60,
            "available_units": 60,
            "amenities": ["Free Wi-Fi", "Power Outlets", "Cafe Car", "Quiet Zone"],
            "cabin_or_class": "Business Class",
        },
        {
            "listing_id": "TRN-EU-412",
            "travel_type": "train",
            "provider": "EuroRail Connect",
            "title": "EuroStar High-Speed 9014",
            "origin": "London",
            "destination": "Paris",
            "departure_date": "2026-12-23",
            "departure_time": "09:31",
            "arrival_time": "12:47",
            "duration": "2h 16m",
            "price": 8250.0,
            "currency": "INR",
            "total_capacity": 80,
            "available_units": 80,
            "amenities": ["Wi-Fi", "2 Bags Included", "Bistro Coach"],
            "cabin_or_class": "Standard Premier",
        },
        {
            "listing_id": "TRN-VB-110",
            "travel_type": "train",
            "provider": "RailExpress",
            "title": "Vande Express 20601",
            "origin": "Bengaluru",
            "destination": "Chennai",
            "departure_date": "2026-12-23",
            "departure_time": "05:50",
            "arrival_time": "10:25",
            "duration": "4h 35m",
            "price": 1990.0,
            "currency": "INR",
            "total_capacity": 70,
            "available_units": 70,
            "amenities": ["Reclining Seats", "Breakfast Included", "Bio-Toilets"],
            "cabin_or_class": "AC Chair Car",
        },
        # Buses
        {
            "listing_id": "BUS-FL-701",
            "travel_type": "bus",
            "provider": "MetroCoach Lines",
            "title": "MetroCoach Sleeper Coach",
            "origin": "New York",
            "destination": "Washington DC",
            "departure_date": "2026-12-22",
            "departure_time": "07:30",
            "arrival_time": "12:00",
            "duration": "4h 30m",
            "price": 2850.0,
            "currency": "INR",
            "total_capacity": 42,
            "available_units": 42,
            "amenities": ["Wi-Fi", "AC", "USB Charging", "Extra Legroom"],
            "cabin_or_class": "Executive Coach",
        },
        {
            "listing_id": "BUS-FL-709",
            "travel_type": "bus",
            "provider": "Pacific Cruiser",
            "title": "Pacific Night Express",
            "origin": "San Francisco",
            "destination": "Los Angeles",
            "departure_date": "2026-12-22",
            "departure_time": "22:00",
            "arrival_time": "05:30+1",
            "duration": "7h 30m",
            "price": 3790.0,
            "currency": "INR",
            "total_capacity": 36,
            "available_units": 36,
            "amenities": ["Sleeper Recline", "Blanket", "Wi-Fi", "Restroom"],
            "cabin_or_class": "Luxury Sleeper",
        },
        {
            "listing_id": "BUS-IN-802",
            "travel_type": "bus",
            "provider": "GreenLine Volvo",
            "title": "GreenLine Multi-Axle AC",
            "origin": "Bengaluru",
            "destination": "Hyderabad",
            "departure_date": "2026-12-23",
            "departure_time": "21:15",
            "arrival_time": "06:00+1",
            "duration": "8h 45m",
            "price": 1850.0,
            "currency": "INR",
            "total_capacity": 38,
            "available_units": 38,
            "amenities": ["GPS Tracking", "Water Bottle", "Charging Point"],
            "cabin_or_class": "AC Sleeper",
        },
        # Hotels
        {
            "listing_id": "HTL-LDN-901",
            "travel_type": "hotel",
            "provider": "Grand Meridian Hotels",
            "title": "The Kensington Grand Hotel",
            "origin": "London",
            "destination": "London",
            "departure_date": "2026-12-23",
            "departure_time": "15:00 Check-in",
            "arrival_time": "11:00 Check-out",
            "duration": "Per Night",
            "price": 15990.0,
            "currency": "INR",
            "total_capacity": 25,
            "available_units": 25,
            "amenities": ["Free Breakfast", "Gym", "High-Speed Wi-Fi", "24h Concierge"],
            "cabin_or_class": "Deluxe King Room",
        },
        {
            "listing_id": "HTL-NYC-902",
            "travel_type": "hotel",
            "provider": "Skyline Suites",
            "title": "Midtown Skyline Suites",
            "origin": "New York",
            "destination": "New York",
            "departure_date": "2026-12-22",
            "departure_time": "14:00 Check-in",
            "arrival_time": "12:00 Check-out",
            "duration": "Per Night",
            "price": 18900.0,
            "currency": "INR",
            "total_capacity": 18,
            "available_units": 18,
            "amenities": ["City View", "Wi-Fi", "Fitness Center", "Workspace"],
            "cabin_or_class": "Executive Queen Studio",
        },
        {
            "listing_id": "HTL-MUM-903",
            "travel_type": "hotel",
            "provider": "Harborview Hospitality",
            "title": "Marine Drive Residency",
            "origin": "Mumbai",
            "destination": "Mumbai",
            "departure_date": "2026-12-23",
            "departure_time": "13:00 Check-in",
            "arrival_time": "11:00 Check-out",
            "duration": "Per Night",
            "price": 9500.0,
            "currency": "INR",
            "total_capacity": 30,
            "available_units": 30,
            "amenities": ["Sea View", "Pool", "Airport Shuttle", "Breakfast Included"],
            "cabin_or_class": "Premier Suite",
        },
    ]


class LocalStore:
    """Thread-safe local JSON-backed store emulating DynamoDB tables & SNS notifications."""

    def __init__(self, data_file: str | None = None, seed: bool = True) -> None:
        self._lock = threading.RLock()
        self._data_file = Path(data_file) if data_file else None
        self.data: dict[str, Any] = {
            "users": {},
            "listings": {},
            "bookings": {},
            "sns_subscriptions": {},
            "sns_notifications": [],
        }
        if self._data_file and self._data_file.exists():
            self._load()
        elif seed:
            for item in default_seed_listings():
                self.data["listings"][item["listing_id"]] = dict(item)
            self._save()

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def _load(self) -> None:
        if not self._data_file:
            return
        with self._lock:
            raw = self._data_file.read_text(encoding="utf-8").strip()
            if raw:
                loaded = json.loads(raw)
                for key in ("users", "listings", "bookings", "sns_subscriptions", "sns_notifications"):
                    if key in loaded:
                        self.data[key] = loaded[key]

    def save(self) -> None:
        self._save()

    def _save(self) -> None:
        if not self._data_file or os.getenv("DISABLE_LOCAL_PERSISTENCE") == "1":
            return
        with self._lock:
            self._data_file.parent.mkdir(parents=True, exist_ok=True)
            self._data_file.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
