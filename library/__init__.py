"""图书馆管理系统。"""
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, request

from .db import init_db

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "library.db"


def _secret_key(data_dir):
    """会话签名密钥：首次运行时随机生成，存在数据目录里（不进版本库）。"""
    key_file = data_dir / "secret.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="ascii")
    return key_file.read_text(encoding="ascii").strip()


def create_app(db_path=None, testing=False):
    db_path = Path(db_path or DEFAULT_DB).resolve()
    init_db(db_path)

    app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="")
    app.config.update(
        DB_PATH=str(db_path),
        TESTING=testing,
        SECRET_KEY=_secret_key(db_path.parent),
        SESSION_COOKIE_NAME="library_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        SEND_FILE_MAX_AGE_DEFAULT=0,
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    )
    app.json.ensure_ascii = False

    from .api import api

    app.register_blueprint(api, url_prefix="/api")

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
        )
        return response

    @app.errorhandler(404)
    def not_found(err):
        if request.path.startswith("/api/"):
            return jsonify(error="接口不存在"), 404
        return err

    @app.errorhandler(500)
    def server_error(err):
        if request.path.startswith("/api/"):
            return jsonify(error="服务器出错了，请稍后再试"), 500
        return err

    return app
