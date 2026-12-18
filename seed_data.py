"""Seed curated flights, trains, buses, and hotels into DynamoDB or LocalStore."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.aws_clients import LocalStore, default_seed_listings, get_aws_clients
from app.config import load_config
from app.repositories import _to_dynamodb


def seed_aws(region: str, listings_table_name: str) -> int:
    clients = get_aws_clients(region)
    table = clients["dynamodb_resource"].Table(listings_table_name)
    listings = default_seed_listings()
    with table.batch_writer() as batch:
        for item in listings:
            batch.put_item(Item=_to_dynamodb(item))
    return len(listings)


def seed_local(data_file: str) -> int:
    store = LocalStore(data_file=data_file, seed=False)
    listings = default_seed_listings()
    with store.lock:
        for item in listings:
            store.data["listings"][item["listing_id"]] = dict(item)
        store.save()
    return len(listings)


def main() -> None:
    cfg = load_config()
    parser = argparse.ArgumentParser(description="Seed travel listings across flights, trains, buses, and hotels.")
    parser.add_argument("--backend", choices=["aws", "local"], default=cfg.STORAGE_BACKEND)
    parser.add_argument("--region", default=cfg.AWS_REGION)
    parser.add_argument("--table", default=cfg.DYNAMODB_LISTINGS_TABLE)
    parser.add_argument("--local-file", default=cfg.LOCAL_DATA_FILE)
    args = parser.parse_args()

    if args.backend == "local":
        count = seed_local(args.local_file)
        print(f"Seeded {count} travel listings into local store ({args.local_file}).")
    else:
        count = seed_aws(args.region, args.table)
        print(f"Seeded {count} travel listings into DynamoDB table '{args.table}' ({args.region}).")


if __name__ == "__main__":
    main()
