"""Application factory: configuration, database and request protection."""
import os
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Flask, render_template, request
from werkzeug.exceptions import HTTPException, SecurityError


def create_app(config=None):
    app = Flask(__name__)
    root = Path(__file__).resolve().parent.parent
    trusted_hosts = os.environ.get("STUDYSPACE_HOSTS", "localhost,127.0.0.1,[::1]")
    hosts = [host.strip() for host in trusted_hosts.split(",") if host.strip()]
    if render_host := os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
        hosts.append(render_host)
    app.config.from_mapping(
        DATA_DIR=Path(os.environ.get("STUDYSPACE_DATA", root / "data")),
        MAX_UPLOAD_BYTES=25 * 1024 * 1024,
        # Leave space for text fields and multipart headers.
        MAX_CONTENT_LENGTH=25 * 1024 * 1024 + 256 * 1024,
        MAX_FORM_MEMORY_SIZE=256 * 1024,
        MAX_FORM_PARTS=160,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("HTTPS_ONLY") == "1",
        SESSION_REFRESH_EACH_REQUEST=False,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_IDLE_SECONDS=1800,
        SESSION_MAX_SECONDS=28800,
        AUTO_BACKUP=os.environ.get("STUDYSPACE_AUTO_BACKUP", "1") == "1",
        SETUP_TOKEN=os.environ.get("STUDYSPACE_SETUP_TOKEN", ""),
        TRUSTED_HOSTS=hosts,
    )
    if config:
        app.config.update(config)
    data = Path(app.config["DATA_DIR"]).resolve()
    app.config["DATA_DIR"] = data
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    (data / "uploads").mkdir(exist_ok=True, mode=0o700)
    secret = data / "secret"
    if not secret.exists():
        try:
            with secret.open("x", encoding="utf-8") as file:
                file.write(secrets.token_hex(32))
            secret.chmod(0o600)
        except FileExistsError:
            pass
    app.secret_key = secret.read_text(encoding="utf-8").strip()
    if len(app.secret_key) < 32:
        raise RuntimeError("The data/secret key must contain at least 32 characters")
    from . import db, security
    db.init_app(app)
    security.init_app(app)
    from .routes import bp
    app.register_blueprint(bp)
    from .features import bp as features_bp, notification_items
    app.register_blueprint(features_bp)

    from .validation import grade_color
    from .uploads import ATTACHMENTS, MAX_FILES, attachment_items
    app.jinja_env.globals["attachment_accept"] = ",".join(sorted(ATTACHMENTS))
    app.jinja_env.globals["max_files"] = MAX_FILES
    app.add_template_filter(attachment_items, "attachment_items")
    app.add_template_filter(grade_color, "grade_color")

    @app.template_filter("date_ru")
    def date_ru(value):
        try:
            return date.fromisoformat(value).strftime("%d.%m.%Y")
        except (ValueError, TypeError):
            return value or "Без срока"

    @app.context_processor
    def common():
        from flask import g
        count = g.get("notification_count")
        if count is None:
            count = len(notification_items())
        return {"u": g.get("user"), "notification_count": count,
                "today": date.today().isoformat(),
                "current_date": datetime.now().strftime("%d.%m.%Y")}

    @app.errorhandler(HTTPException)
    def http_error(error):
        if isinstance(error, SecurityError):
            return "Invalid server address.", 400, {"Content-Type": "text/plain; charset=utf-8"}
        messages = {400: "Проверьте данные формы и попробуйте ещё раз.",
                    403: "У вашего аккаунта нет доступа к этой странице.",
                    404: "Страница или файл не найдены.",
                    413: "Общий размер файлов не должен превышать 25 МБ.",
                    429: "Слишком много попыток входа. Повторите через 15 минут.",
                    405: "Этот способ обращения к странице не поддерживается."}
        message = messages.get(error.code, "Не удалось выполнить запрос.")
        if error.code == 400 and not error.description.startswith("The "):
            message = error.description
        response = app.make_response((render_template("error.html", code=error.code, message=message), error.code))
        if error.code == 429:
            response.headers["Retry-After"] = "900"
        return response

    @app.errorhandler(500)
    def server_error(error):
        return render_template("error.html", code=500,
                               message="Не удалось сохранить изменения. Попробуйте позже."), 500

    @app.after_request
    def in_page_redirect(response):
        if request.headers.get("X-StudySpace-Navigation") == "1" and response.status_code in {302, 303} and response.location:
            response.headers["X-StudySpace-Location"] = response.location
            del response.headers["Location"]
            response.status_code = 204
            response.set_data(b"")
        return response
    return app
