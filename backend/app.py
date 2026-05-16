"""Flask application entry point."""

import atexit
from flask import Flask
from flask_cors import CORS

from config import Config
from database import init_db
from routes.portfolio import portfolio_bp
from routes.prices import prices_bp
from routes.performance import performance_bp
from routes.market import market_bp
from scheduler import create_scheduler


def create_app() -> Flask:
    """Application factory — initialises DB, registers blueprints, starts scheduler."""
    app = Flask(__name__)
    app.config.from_object(Config)

    CORS(app, origins=Config.CORS_ORIGINS)

    init_db()

    app.register_blueprint(portfolio_bp)
    app.register_blueprint(prices_bp)
    app.register_blueprint(performance_bp)
    app.register_blueprint(market_bp)

    scheduler = create_scheduler()
    scheduler.start()
    atexit.register(lambda: scheduler.shutdown(wait=False))

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(
        host="0.0.0.0",
        port=5000,
        debug=Config.DEBUG,
    )
