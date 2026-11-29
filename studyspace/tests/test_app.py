"""Integration tests use temporary data only: python -m unittest discover -s tests -v."""
import io
import json
import sqlite3
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from werkzeug.security import check_password_hash

from studyspace_app import create_app
from studyspace_app.db import backup, get_db, query, write
from studyspace_app.security import digest

PASSWORD = "test-password-123"
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"


class ClassroomTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.app = create_app({"TESTING": True, "DATA_DIR": self.folder.name})
        self.teacher = self.app.test_client()
        self.post(self.teacher, "/setup", name="Teacher", login="teacher", password=PASSWORD)
        self.post(self.teacher, "/add_student", name="Anna", login="anna", password=PASSWORD)
        self.post(self.teacher, "/add_student", name="Boris", login="boris", password=PASSWORD)
        with self.app.app_context():
            self.anna_id = query("SELECT id FROM users WHERE login='anna'", one=True)["id"]
            self.boris_id = query("SELECT id FROM users WHERE login='boris'", one=True)["id"]
        self.anna = self.login("anna")
        self.boris = self.login("boris")

    def token(self, client):
        with client.session_transaction() as session:
            token = session.get("csrf")
        if not token:
            client.get("/login")
            with client.session_transaction() as session:
                token = session["csrf"]
        return token

    def post(self, client, path, **data):
        data.setdefault("csrf", self.token(client))
        return client.post(path, data=data)

    def login(self, name, password=PASSWORD):
        client = self.app.test_client()
        response = self.post(client, "/login", login=name, password=password)
        self.assertEqual(response.status_code, 302)
        return client

    def test_password_rules_apply_to_creation_change_and_reset(self):
        from studyspace_app.validation import valid_password
        for value in ("abc12", "abcdef", "123456", "пароль1"):
            self.assertFalse(valid_password(value))
            self.assertEqual(self.post(self.teacher, "/add_student", name="Invalid", login="invalid", password=value).status_code, 400)
            self.assertEqual(self.post(self.teacher, f"/student/{self.anna_id}/reset-password", password=value).status_code, 400)
            self.assertEqual(self.post(self.anna, "/account", current_password=PASSWORD, password=value).status_code, 400)
        self.assertTrue(valid_password("abc123"))
        self.assertEqual(self.post(self.teacher, "/add_student", name="New", login="newstudent", password="abc123").status_code, 302)
        self.assertEqual(self.post(self.anna, "/account", current_password=PASSWORD, password="abc123").status_code, 302)
        self.login("anna", "abc123")

    def test_forgot_password_notifies_teacher_and_reset_resolves_request(self):
        guest = self.app.test_client()
        self.assertEqual(guest.post("/forgot-password", data={"login": "anna"}).status_code, 400)
        for name in ("anna", "anna", "unknown", "teacher"):
            self.assertEqual(self.post(guest, "/forgot-password", login=name).status_code, 302)
        with self.app.app_context():
            self.assertEqual(query("SELECT COUNT(*) n FROM password_reset_requests", one=True)["n"], 1)
        self.assertIn("Нужно поменять пароль ученику", self.teacher.get("/notifications").get_data(as_text=True))
        self.assertNotIn("Нужно поменять пароль ученику", self.boris.get("/notifications").get_data(as_text=True))
        self.assertEqual(self.post(self.boris, f"/student/{self.anna_id}/reset-password", password="abc123").status_code, 403)
        self.assertEqual(self.post(self.teacher, f"/student/{self.anna_id}/reset-password", password="abc123").status_code, 302)
        self.assertEqual(self.anna.get("/").status_code, 302)
        with self.app.app_context():
            self.assertEqual(query("SELECT COUNT(*) n FROM password_reset_requests", one=True)["n"], 0)
        self.login("anna", "abc123")

    def add_homework(self, attachment=None):
        data = {"title": "Reading practice", "body": "Read and explain", "due": "2027-01-02"}
        if attachment:
            data["attachment"] = attachment
        response = self.post(self.teacher, f"/student/{self.anna_id}/add/homework", **data)
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            return dict(query("SELECT * FROM homework ORDER BY id DESC", one=True))

    def add_test(self):
        response = self.post(self.teacher, f"/student/{self.anna_id}/add/test", title="Vocabulary",
                             q1="Choose the word", o1_0="one", o1_1="two", o1_2="three", o1_3="four", c1="2")
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            return query("SELECT id FROM tests", one=True)["id"]

    def test_complete_learning_workflow(self):
        self.assertEqual(self.teacher.get("/").status_code, 200)
        self.assertEqual(self.anna.get("/").status_code, 200)
        response = self.post(self.teacher, f"/student/{self.anna_id}/add/lesson",
                             title="Conversation", day="2027-01-01", time="15:30")
        self.assertEqual(response.status_code, 302)
        homework = self.add_homework((io.BytesIO(PDF), "reading.pdf"))
        with self.anna.get(f"/media/{homework['attachment']}") as response:
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.post(self.anna, f"/submit/{homework['id']}", body="My answer").status_code, 302)
        with self.app.app_context():
            sid = query("SELECT id FROM submissions", one=True)["id"]
        self.assertEqual(self.post(self.teacher, f"/grade/{sid}", grade="5", feedback="Great work!").status_code, 302)
        self.assertIn(b"Great work!", self.anna.get("/").data)
        tid = self.add_test()
        response = self.anna.get(f"/test/{tid}")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'"correct"', response.data)
        result = self.post(self.anna, f"/test/{tid}", a0="2")
        self.assertEqual(result.status_code, 302)
        self.assertEqual(self.anna.get(result.location).status_code, 200)
        self.anna.get(result.location)
        with self.app.app_context():
            records = query("SELECT score,total FROM results")
            self.assertEqual(len(records), 1, "Refreshing the result must not add an attempt")
            self.assertEqual(tuple(records[0]), (1, 1))

    def test_student_cannot_access_other_student_data(self):
        homework = self.add_homework((io.BytesIO(PDF), "private.pdf"))
        tid = self.add_test()
        result = self.post(self.anna, f"/test/{tid}", a0="2")
        for path in (f"/media/{homework['attachment']}", f"/test/{tid}", result.location):
            self.assertEqual(self.boris.get(path).status_code, 404, path)
        self.assertEqual(self.post(self.boris, f"/submit/{homework['id']}", body="intrusion").status_code, 404)
        self.assertEqual(self.boris.get(f"/student/{self.anna_id}").status_code, 403)
        self.assertEqual(self.post(self.boris, "/add_student", name="X", login="xxx", password=PASSWORD).status_code, 403)
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get(f"/media/{homework['attachment']}").status_code, 302)
        self.assertEqual(self.teacher.get("/media/secret").status_code, 404)
        self.assertEqual(self.teacher.get("/data/study.db").status_code, 404)

    def test_csrf_and_security_headers(self):
        for token in ("", "invalid", "неверный"):
            response = self.teacher.post("/add_student", data={"csrf": token, "name": "X"})
            self.assertEqual(response.status_code, 400)
        response = self.teacher.post("/logout", data={"csrf": self.token(self.teacher)}, headers={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(response.status_code, 403)
        response = self.teacher.get("/")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertIn("script-src 'self'", response.headers["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", response.headers["Content-Security-Policy"])
        response = self.app.test_client().get("/login")
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertEqual(self.teacher.get("/", headers={"Host": "attacker.example"}).status_code, 400)
        secure_app = create_app({"TESTING": True, "DATA_DIR": self.folder.name, "SESSION_COOKIE_SECURE": True})
        secure_response = secure_app.test_client().get("/login", base_url="https://localhost")
        self.assertIn("Secure", secure_response.headers.get("Set-Cookie", ""))
        self.assertEqual(secure_response.headers["Strict-Transport-Security"], "max-age=31536000")

    def test_fake_upload_is_rejected_and_does_not_persist(self):
        response = self.post(self.teacher, f"/student/{self.anna_id}/add/homework",
                             title="Fake", body="Example", due="", attachment=(io.BytesIO(b"<script>alert(1)</script>"), "fake.pdf"))
        self.assertEqual(response.status_code, 400)
        with self.app.app_context():
            self.assertFalse(query("SELECT id FROM homework"))
        self.assertEqual(list((Path(self.folder.name) / "uploads").iterdir()), [])

    def test_partial_upload_is_cleaned_up_when_second_file_fails(self):
        homework = self.add_homework()
        response = self.post(self.anna, f"/submit/{homework['id']}", body="answer",
                             attachment=(io.BytesIO(PDF), "valid.pdf"), audio=(io.BytesIO(b"bad"), "fake.mp3"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list((Path(self.folder.name) / "uploads").iterdir()), [])
        with self.app.app_context():
            self.assertFalse(query("SELECT id FROM submissions"))

    def test_upload_mime_download_and_range(self):
        homework = self.add_homework((io.BytesIO(PDF), "reading.pdf"))
        response = self.anna.get(f"/media/{homework['attachment']}")
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        response.close()
        # PCM WAV header used to check that a private audio endpoint supports seeking.
        wav = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 100
        self.assertEqual(self.post(self.anna, f"/submit/{homework['id']}", audio=(io.BytesIO(wav), "voice.wav")).status_code, 302)
        with self.app.app_context():
            name = query("SELECT audio FROM submissions", one=True)["audio"]
        response = self.anna.get(f"/media/{name}", headers={"Range": "bytes=0-9"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.mimetype, "audio/wav")
        response.close()

    def test_form_validation(self):
        for fields in ({"title": " ", "day": "2027-01-01", "time": "15:30"},
                       {"title": "Test", "day": "2027-02-30", "time": "15:30"},
                       {"title": "Test", "day": "2027-01-01", "time": "99:99"}):
            self.assertEqual(self.post(self.teacher, f"/student/{self.anna_id}/add/lesson", **fields).status_code, 400)
        for correct in ("9", "nope", ""):
            self.assertEqual(self.post(self.teacher, f"/student/{self.anna_id}/add/test", title="Test",
                                      q1="Q", o1_0="A", o1_1="B", o1_2="C", o1_3="D", c1=correct).status_code, 400)
        self.assertEqual(self.post(self.teacher, "/add_student", name="Short", login="short", password="12345678").status_code, 400)
        homework = self.add_homework()
        self.assertEqual(self.post(self.anna, f"/submit/{homework['id']}", body=" ").status_code, 400)
        tid = self.add_test()
        self.assertEqual(self.post(self.anna, f"/test/{tid}").status_code, 400)

    def test_login_rate_limit_is_persistent(self):
        client = self.app.test_client()
        for _ in range(5):
            self.assertEqual(self.post(client, "/login", login="teacher", password="wrong").status_code, 401)
        second_app = create_app({"TESTING": True, "DATA_DIR": self.folder.name})
        blocked = self.post(second_app.test_client(), "/login", login="teacher", password=PASSWORD)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.headers["Retry-After"], "900")
        with self.app.app_context():
            write("UPDATE login_attempts SET created=?", (int(time.time()) - 901,))
        self.assertEqual(self.post(client, "/login", login="teacher", password=PASSWORD).status_code, 302)

    def test_password_hashes_and_sql_injection(self):
        with self.app.app_context():
            hashed = query("SELECT password FROM users WHERE login='anna'", one=True)["password"]
        self.assertNotEqual(hashed, PASSWORD)
        self.assertTrue(check_password_hash(hashed, PASSWORD))
        client = self.app.test_client()
        self.assertEqual(self.post(client, "/login", login="' OR 1=1 --", password=PASSWORD).status_code, 401)

    def test_ip_limit_covers_rotating_unknown_logins(self):
        client = self.app.test_client()
        with self.app.app_context():
            write("DELETE FROM login_attempts")
        for i in range(20):
            self.assertEqual(self.post(client, "/login", login=f"unknown-{i}", password="wrong").status_code, 401)
        self.assertEqual(self.post(client, "/login", login="another-login", password="wrong").status_code, 429)

    def test_xss_is_escaped(self):
        self.post(self.teacher, "/add_student", name='<script>alert("xss")</script>', login="xss", password=PASSWORD)
        response = self.teacher.get("/")
        self.assertNotIn(b'<script>alert("xss")</script>', response.data)
        self.assertIn(b"&lt;script&gt;", response.data)

    def test_session_expires_and_logout_revokes_replayed_cookie(self):
        cookie = self.anna.get_cookie("session").value
        self.post(self.anna, "/logout")
        self.anna.set_cookie("session", cookie)
        self.assertEqual(self.anna.get("/").status_code, 302)
        client = self.login("anna")
        with client.session_transaction() as session:
            token = session["auth"]
        with self.app.app_context():
            write("UPDATE auth_sessions SET touched=? WHERE token=?", (int(time.time()) - 1801, digest(token)))
        self.assertEqual(client.get("/").status_code, 302)
        client = self.login("anna")
        with client.session_transaction() as session:
            token = session["auth"]
        with self.app.app_context():
            write("UPDATE auth_sessions SET created=? WHERE token=?", (int(time.time()) - 28801, digest(token)))
        self.assertEqual(client.get("/").status_code, 302)

    def test_password_change_revokes_other_sessions(self):
        other = self.login("anna")
        response = self.post(self.anna, "/account", current_password=PASSWORD, password="new-password-1234")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(other.get("/").status_code, 302)
        self.assertEqual(self.anna.get("/").status_code, 200)
        self.login("anna", "new-password-1234")

    def test_teacher_can_reset_student_access(self):
        response = self.post(self.teacher, f"/student/{self.anna_id}/reset-password", password="reset-password-123")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.anna.get("/").status_code, 302)
        self.login("anna", "reset-password-123")

    def test_size_limit_and_empty_upload(self):
        self.app.config["MAX_CONTENT_LENGTH"] = 1024
        response = self.post(self.teacher, f"/student/{self.anna_id}/add/homework", title="Large", body="x" * 2000)
        self.assertEqual(response.status_code, 413)

    def test_backup_contains_database_key_and_uploads(self):
        homework = self.add_homework((io.BytesIO(PDF), "reading.pdf"))
        with self.app.app_context():
            path = backup()
        with zipfile.ZipFile(path) as archive:
            self.assertIn("study.db", archive.namelist())
            self.assertIn("secret", archive.namelist())
            self.assertIn(f"uploads/{homework['attachment']}", archive.namelist())
        self.assertEqual(self.teacher.get("/data/backups/" + path.name).status_code, 404)


class SetupAndMigrationTests(unittest.TestCase):
    def test_remote_setup_is_closed_without_configured_secret(self):
        with tempfile.TemporaryDirectory() as folder:
            app = create_app({"TESTING": True, "DATA_DIR": folder, "SETUP_TOKEN": ""})
            client = app.test_client()
            client.get("/setup")
            with client.session_transaction() as session:
                token = session["csrf"]
            response = client.post("/setup", data={"csrf": token, "name": "Teacher", "login": "teacher", "password": PASSWORD},
                                   environ_overrides={"REMOTE_ADDR": "192.0.2.1"}, headers={"X-Forwarded-For": "127.0.0.1"})
            self.assertEqual(response.status_code, 403)

    def test_remote_setup_requires_explicit_secret(self):
        with tempfile.TemporaryDirectory() as folder:
            app = create_app({"TESTING": True, "DATA_DIR": folder, "SETUP_TOKEN": "setup-secret-123"})
            client = app.test_client()
            client.get("/setup")
            with client.session_transaction() as session:
                token = session["csrf"]
            form = {"csrf": token, "name": "Teacher", "login": "teacher", "password": PASSWORD}
            self.assertEqual(client.post("/setup", data=form, environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code, 403)
            form["setup_token"] = "setup-secret-123"
            self.assertEqual(client.post("/setup", data=form, environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code, 302)
            self.assertEqual(client.post("/setup", data=form).status_code, 400)
            self.assertEqual(client.get("/setup").status_code, 302)
            with app.app_context():
                self.assertEqual(query("SELECT COUNT(*) n FROM users WHERE role='teacher'", one=True)["n"], 1)

    def test_legacy_database_is_preserved_and_backed_up_once(self):
        with tempfile.TemporaryDirectory() as folder:
            connection = sqlite3.connect(Path(folder) / "study.db")
            connection.executescript("CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT,login TEXT UNIQUE,password TEXT,role TEXT); INSERT INTO users VALUES(1,'Legacy','legacy','hash','student');")
            connection.close()
            app = create_app({"TESTING": True, "DATA_DIR": folder})
            with app.app_context():
                self.assertEqual(query("SELECT name FROM users WHERE id=1", one=True)["name"], "Legacy")
                self.assertEqual(get_db().execute("PRAGMA user_version").fetchone()[0], 5)
            create_app({"TESTING": True, "DATA_DIR": folder})
            copies = list((Path(folder) / "backups").glob("before-v2-*.sqlite3"))
            self.assertEqual(len(copies), 1)


if __name__ == "__main__":
    unittest.main()
