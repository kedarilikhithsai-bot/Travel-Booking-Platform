"""Application entry point for local development and production WSGI serving."""

import argparse
import os

from app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Unified Travel Booking Platform server.")
    parser.add_argument(
        "--local",
        action="store_true",
        help="Run using local JSON/in-memory storage instead of AWS DynamoDB and SNS.",
    )
    parser.add_argument("--host", default=None, help="Bind host (default from HOST env or 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default from PORT env or 8000)")
    args = parser.parse_args()

    if args.local:
        os.environ["STORAGE_BACKEND"] = "local"
        os.environ.setdefault("APP_ENV", "development")

    app = create_app()
    host = args.host or app.config["HOST"]
    port = args.port or app.config["PORT"]
    debug = app.config["APP_ENV"] == "development"
    app.run(host=host, port=port, debug=debug)


# WSGI callable for Gunicorn: `gunicorn -w 4 -b 127.0.0.1:8000 run:app`
if __name__ != "__main__":
    app = create_app()
else:
    main()
