"""Blueprint registration for REST API endpoints."""

from flask import Flask

from app.routes.auth_routes import auth_bp
from app.routes.booking_routes import booking_bp
from app.routes.search_routes import search_bp


def register_routes(app: Flask) -> None:
    """Attach all API blueprints to the Flask application."""
    app.register_blueprint(auth_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(booking_bp)
