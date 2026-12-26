"""Flask application factory (v2).

* Deny-by-default authentication on /api/*.
* SQLAlchemy session per request; Alembic migrations in production, create_all in dev/tests.
* Background scheduler (prices, FX, snapshots, alerts, summaries) unless disabled.
"""

from __future__ import annotations

import atexit
import importlib
import logging
import threading

from flask import Flask, jsonify, request
from flask_cors import CORS

from config import Config
from db import SessionLocal, create_all, init_engine

BLUEPRINTS = ("api.auth", "api.ledger", "api.views", "api.tax", "api.planning", "api.budget", "api.imports",
              "api.integrations", "api.alerts", "api.market", "api.reports", "api.assistant")
RATE_LIMITED = {"auth.login": "10 per minute", "auth.register": "5 per minute", "auth.totp_disable": "5 per minute",
                "auth.change_password": "5 per minute"}

log = logging.getLogger("investdashboard")


def init_database(testing: bool = False) -> None:
    """Tests: create tables directly. Dev and production: Alembic migrations, so a database created in
    development can later run in production. A database created by an older create_all() is stamped."""
    init_engine()
    if testing:
        create_all()
        return
    from pathlib import Path

    from alembic import command
    from alembic.config import Config as AlembicConfig
    from sqlalchemy import inspect as sa_inspect

    from db import get_engine
    here = Path(__file__).parent
    cfg = AlembicConfig(str(here / "alembic.ini"))
    cfg.set_main_option("script_location", str(here / "migrations"))
    cfg.set_main_option("sqlalchemy.url", Config.database_url().replace("%", "%%"))
    cfg.attributes["configure_logger"] = False
    tables = set(sa_inspect(get_engine()).get_table_names())
    if "households" in tables and "alembic_version" not in tables:
        command.stamp(cfg, "0001")
    command.upgrade(cfg, "head")


def create_app(testing: bool = False) -> Flask:
    if testing:
        Config.TESTING = True
    Config.validate()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = Config.SECRET_KEY
    if Config.TRUST_PROXY:
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=Config.TRUST_PROXY, x_proto=Config.TRUST_PROXY)
    app.config["MAX_CONTENT_LENGTH"] = Config.MAX_UPLOAD_MB * 1024 * 1024 + 64 * 1024

    CORS(app, origins=Config.CORS_ORIGINS, supports_credentials=False,
         allow_headers=["Authorization", "Content-Type"], methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
         expose_headers=["Content-Disposition"])

    init_database(testing)

    from security.auth import auth_guard
    app.before_request(auth_guard)

    for mod in BLUEPRINTS:
        app.register_blueprint(importlib.import_module(mod).bp)

    if not Config.TESTING:
        from flask_limiter import Limiter
        from flask_limiter.util import get_remote_address
        limiter = Limiter(get_remote_address, app=app, storage_uri="memory://")
        for endpoint, limit in RATE_LIMITED.items():
            if endpoint in app.view_functions:
                app.view_functions[endpoint] = limiter.limit(limit)(app.view_functions[endpoint])

    from api.common import ApiError

    @app.errorhandler(ApiError)
    def _api_error(e: ApiError):
        SessionLocal.rollback()
        return jsonify({"ok": False, "data": None, "error": e.message}), e.status

    @app.errorhandler(Exception)
    def _unhandled(e: Exception):
        from werkzeug.exceptions import HTTPException
        SessionLocal.rollback()
        if isinstance(e, HTTPException):
            return jsonify({"ok": False, "data": None, "error": e.description}), e.code
        log.exception("Unhandled error on %s %s", request.method, request.path)
        msg = str(e) if (Config.DEV_MODE or Config.TESTING) else "Error interno del servidor"
        return jsonify({"ok": False, "data": None, "error": msg}), 500

    @app.after_request
    def _security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.teardown_appcontext
    def _remove_session(_exc):
        SessionLocal.remove()

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "data": {"status": "up", "version": "2.0.0"}, "error": None})

    if not testing and Config.ENABLE_SCHEDULER:
        _start_background(app)
    return app


def _start_background(app: Flask) -> None:
    from scheduler import create_scheduler, startup_tasks
    sched = create_scheduler(app)
    sched.start()
    atexit.register(lambda: sched.shutdown(wait=False))
    threading.Thread(target=startup_tasks, args=(app,), daemon=True, name="startup-backfill").start()


if __name__ == "__main__":
    application = create_app()
    application.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG, use_reloader=False)
