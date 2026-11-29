"""CSRF, revocable sessions, persistent rate limiting and response headers."""
import functools
import hashlib
import hmac
import secrets
import time

from flask import abort, current_app, g, redirect, request, session, url_for
from werkzeug.security import generate_password_hash

from .db import get_db, query, write


def digest(value):
    return hmac.new(current_app.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def login_user(user_id):
    old = session.get("auth", "")
    if old:
        write("DELETE FROM auth_sessions WHERE token=?", (digest(old),))
    session.clear()
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with get_db() as connection:
        created = connection.execute(
            """INSERT INTO auth_sessions(token,user_id,created,touched)
               SELECT ?,id,?,? FROM users WHERE id=? AND role IN ('student','teacher')""",
            (digest(token), now, now, user_id),
        ).rowcount
        if not created:
            abort(403)
    session.update(auth=token, csrf=secrets.token_hex(32))
    session.permanent = True


def auth(role=None):
    def decorate(function):
        @functools.wraps(function)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("web.login"))
            if role and g.user["role"] != role:
                abort(403)
            return function(*args, **kwargs)
        return wrapped
    return decorate


def login_buckets(login):
    return (digest("login:" + login.casefold()), digest("ip:" + (request.remote_addr or "unknown")))


def reserve_login_attempt(login):
    """Reserve before password hashing to cover concurrent login attempts."""
    buckets = login_buckets(login)
    now = int(time.time())
    connection = get_db()
    limited = False
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM login_attempts WHERE created<=?", (now - 900,))
        for bucket, limit in zip(buckets, (5, 20)):
            count = connection.execute("SELECT COUNT(*) FROM login_attempts WHERE bucket=?", (bucket,)).fetchone()[0]
            if count >= limit:
                limited = True
        if not limited:
            connection.executemany("INSERT INTO login_attempts(bucket,created) VALUES(?,?)", [(b, now) for b in buckets])
    if limited:
        abort(429)


def init_app(app):
    app.config["DUMMY_PASSWORD_HASH"] = generate_password_hash(secrets.token_urlsafe(32))

    @app.before_request
    def protect_request():
        g.user = None
        g.saved_uploads = []
        if request.endpoint == "static":
            return
        token = session.get("auth", "")
        now = int(time.time())
        if token:
            record = query("SELECT * FROM auth_sessions WHERE token=?", (digest(token),), one=True)
            if record and now - record["touched"] < app.config["SESSION_IDLE_SECONDS"] and now - record["created"] < app.config["SESSION_MAX_SECONDS"]:
                g.user = query("SELECT id,name,login,role FROM users WHERE id=? AND role IN ('student','teacher')",
                               (record["user_id"],), one=True)
                if g.user and request.endpoint != "features.notification_updates":
                    write("UPDATE auth_sessions SET touched=? WHERE token=?", (now, digest(token)))
            if not g.user:
                write("DELETE FROM auth_sessions WHERE token=?", (digest(token),))
                session.clear()
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(32)
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if not hmac.compare_digest(session["csrf"].encode(), request.form.get("csrf", "").encode()):
                abort(400, "Сессия формы истекла. Обновите страницу и повторите действие.")
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                abort(403)
        if request.endpoint in {"web.login", "web.setup"}:
            with get_db() as connection:
                connection.execute("DELETE FROM auth_sessions WHERE created<=? OR touched<=?",
                                   (now - app.config["SESSION_MAX_SECONDS"], now - app.config["SESSION_IDLE_SECONDS"]))

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "media-src 'self' blob:; connect-src 'self'; object-src 'none'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store, private, max-age=0"
            response.headers["Pragma"] = "no-cache"
        if app.config["SESSION_COOKIE_SECURE"]:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if response.status_code >= 400:
            cleanup_uploads()
        return response

    def cleanup_uploads():
        for path in g.get("saved_uploads", []):
            path.unlink(missing_ok=True)
        g.saved_uploads = []

    @app.teardown_request
    def cleanup_failed_request(error):
        if error:
            cleanup_uploads()
