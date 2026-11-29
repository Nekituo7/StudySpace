"""SQLite access with a connection per request and compatible schema migration."""
import sqlite3
import zipfile
import threading
import time
from datetime import datetime, timezone

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT,login TEXT UNIQUE,password TEXT,role TEXT);
CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY,student INTEGER,day TEXT,time TEXT,title TEXT);
CREATE TABLE IF NOT EXISTS homework(id INTEGER PRIMARY KEY,student INTEGER,title TEXT,body TEXT,due TEXT,attachment TEXT);
CREATE TABLE IF NOT EXISTS submissions(id INTEGER PRIMARY KEY,homework INTEGER,student INTEGER,body TEXT,attachment TEXT,audio TEXT,grade TEXT,feedback TEXT);
CREATE TABLE IF NOT EXISTS tests(id INTEGER PRIMARY KEY,student INTEGER,title TEXT,questions TEXT);
CREATE TABLE IF NOT EXISTS results(id INTEGER PRIMARY KEY,test INTEGER,student INTEGER,score INTEGER,total INTEGER,answers TEXT);
CREATE TABLE IF NOT EXISTS auth_sessions(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL,created INTEGER NOT NULL,touched INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS login_attempts(bucket TEXT NOT NULL,created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_user ON auth_sessions(user_id);
CREATE INDEX IF NOT EXISTS attempts_bucket ON login_attempts(bucket,created);
CREATE INDEX IF NOT EXISTS lessons_student ON lessons(student,day,time);
CREATE INDEX IF NOT EXISTS homework_student ON homework(student);
CREATE INDEX IF NOT EXISTS submissions_student ON submissions(student,homework);
CREATE INDEX IF NOT EXISTS tests_student ON tests(student);
CREATE INDEX IF NOT EXISTS results_student ON results(student);
PRAGMA user_version=2;
"""

BACKUP_LOCK = threading.Lock()


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATA_DIR"] / "study.db", timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.create_function("CASEFOLD", 1, lambda value: (value or "").casefold(), deterministic=True)
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


def query(sql, args=(), one=False):
    cursor = get_db().execute(sql, args)
    return cursor.fetchone() if one else cursor.fetchall()


def write(sql, args=()):
    connection = get_db()
    with connection:
        return connection.execute(sql, args).lastrowid


def student_event(connection, student, kind, item, title, detail=""):
    connection.execute(
        "INSERT INTO student_events(student,kind,item,title,detail) VALUES(?,?,?,?,?)",
        (student, kind, item, title, detail),
    )


def close_db(error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")


def snapshot(destination):
    target = sqlite3.connect(destination)
    try:
        get_db().backup(target)
    finally:
        target.close()


def backup(automatic=False):
    """Stop the service first to include a consistent uploads directory."""
    data = current_app.config["DATA_DIR"]
    folder = data / "backups" / "automatic" if automatic else data / "backups"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = timestamp()
    database = folder / f"snapshot-{stamp}.sqlite3"
    snapshot(database)
    target = folder / f"studyspace-{stamp}.zip"
    try:
        partial = target.with_suffix(".partial")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(database, "study.db")
            archive.write(data / "secret", "secret")
            for file in (data / "uploads").iterdir():
                if file.is_file():
                    archive.write(file, f"uploads/{file.name}")
        partial.chmod(0o600)
        partial.replace(target)
    finally:
        database.unlink(missing_ok=True)
        target.with_suffix(".partial").unlink(missing_ok=True)
    return target


def automatic_backup():
    """Daily on startup/traffic; request writes share this lock during snapshots."""
    folder = current_app.config["DATA_DIR"] / "backups" / "automatic"
    copies = sorted(folder.glob("studyspace-*.zip")) if folder.exists() else []
    if copies and time.time() - copies[-1].stat().st_mtime < 86400:
        return
    backup(automatic=True)
    copies = sorted(folder.glob("studyspace-*.zip"))
    for old in copies[:-7]:
        old.unlink()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        connection = get_db()
        if connection.execute("PRAGMA user_version").fetchone()[0] < 2:
            exists = connection.execute("SELECT name FROM sqlite_master WHERE name='users'").fetchone()
            if exists:
                folder = app.config["DATA_DIR"] / "backups"
                folder.mkdir(exist_ok=True, mode=0o700)
                snapshot(folder / f"before-v2-{timestamp()}.sqlite3")
            connection.executescript(SCHEMA)
        if connection.execute("PRAGMA user_version").fetchone()[0] < 3:
            folder = app.config["DATA_DIR"] / "backups"
            folder.mkdir(exist_ok=True, mode=0o700)
            snapshot(folder / f"before-v3-{timestamp()}.sqlite3")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                for table in ("homework", "tests"):
                    if "topic" not in [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]:
                        connection.execute(f"ALTER TABLE {table} ADD COLUMN topic TEXT NOT NULL DEFAULT ''")
                connection.execute("CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL DEFAULT '',questions TEXT NOT NULL DEFAULT '[]',topic TEXT NOT NULL DEFAULT '',attachment TEXT NOT NULL DEFAULT '')")
                connection.execute("CREATE TABLE IF NOT EXISTS dismissed_notifications(user_id INTEGER NOT NULL,key TEXT NOT NULL,PRIMARY KEY(user_id,key))")
                if "created" not in [r[1] for r in connection.execute("PRAGMA table_info(results)")]:
                    connection.execute("ALTER TABLE results ADD COLUMN created TEXT NOT NULL DEFAULT ''")
                if "status" not in [r[1] for r in connection.execute("PRAGMA table_info(lessons)")]:
                    connection.execute("ALTER TABLE lessons ADD COLUMN status TEXT NOT NULL DEFAULT 'scheduled'")
                connection.execute("PRAGMA user_version=3")
        with connection:
            connection.execute("CREATE TABLE IF NOT EXISTS password_reset_requests(id INTEGER PRIMARY KEY AUTOINCREMENT,student INTEGER NOT NULL UNIQUE)")
            connection.execute("CREATE TABLE IF NOT EXISTS attachment_names(name TEXT PRIMARY KEY, original TEXT NOT NULL)")
        if connection.execute("PRAGMA user_version").fetchone()[0] < 4:
            folder = app.config["DATA_DIR"] / "backups"
            folder.mkdir(exist_ok=True, mode=0o700)
            snapshot(folder / f"before-v4-{timestamp()}.sqlite3")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                for table in ("homework", "tests"):
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN source_material INTEGER")
                    connection.execute(f"CREATE INDEX IF NOT EXISTS {table}_source ON {table}(source_material)")
                connection.execute("ALTER TABLE tests ADD COLUMN due TEXT NOT NULL DEFAULT ''")
                # Recover old library copies only when their entire content matches one material.
                for table, kind, fields in (("homework", "homework", ("title", "body", "topic", "attachment")), ("tests", "test", ("title", "questions", "topic"))):
                    match = " AND ".join(f"COALESCE(m.{field},'')=COALESCE({table}.{field},'')" for field in fields)
                    where = f"m.kind='{kind}' AND {match}"
                    connection.execute(f"UPDATE {table} SET source_material=(SELECT m.id FROM materials m WHERE {where}) WHERE (SELECT COUNT(*) FROM materials m WHERE {where})=1")
                connection.execute("PRAGMA user_version=4")
        if connection.execute("PRAGMA user_version").fetchone()[0] < 5:
            folder = app.config["DATA_DIR"] / "backups"
            folder.mkdir(exist_ok=True, mode=0o700)
            snapshot(folder / f"before-v5-{timestamp()}.sqlite3")
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute("PRAGMA user_version").fetchone()[0] < 5:
                    connection.execute("ALTER TABLE lessons ADD COLUMN meeting_url TEXT NOT NULL DEFAULT ''")
                    connection.execute("ALTER TABLE results ADD COLUMN questions_snapshot TEXT")
                    connection.execute("UPDATE results SET questions_snapshot=(SELECT questions FROM tests WHERE tests.id=results.test)")
                    connection.execute("""CREATE TABLE student_events(
                        id INTEGER PRIMARY KEY, student INTEGER NOT NULL, kind TEXT NOT NULL,
                        item INTEGER NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT ''
                    )""")
                    connection.execute("CREATE INDEX student_events_student ON student_events(student,id)")
                    connection.execute("PRAGMA user_version=5")
        if app.config.get("AUTO_BACKUP") and not app.testing:
            with BACKUP_LOCK:
                automatic_backup()

    @app.before_request
    def backup_before_changes():
        from flask import request
        if app.testing or not app.config.get("AUTO_BACKUP") or request.endpoint in {"static", "features.notification_updates"}:
            return
        BACKUP_LOCK.acquire()
        g.backup_locked = True
        try:
            automatic_backup()
        except Exception:
            app.logger.exception("Automatic backup failed")
            # A write must not proceed without its due backup.
            raise

    @app.teardown_request
    def release_backup_lock(error):
        if g.pop("backup_locked", False):
            BACKUP_LOCK.release()
