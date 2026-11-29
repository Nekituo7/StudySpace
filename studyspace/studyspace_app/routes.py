"""Role-scoped pages and actions for the single-teacher classroom."""
import hmac
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

from flask import (Blueprint, abort, current_app, flash, g, redirect,
                   render_template, request, send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db, query, student_event, write
from .security import auth, digest, login_buckets, login_user, reserve_login_attempt
from .uploads import AUDIO, DOCUMENTS, MAX_FILES, MIMES, attachment_keys, save, save_attachments, uploaded_files
from .validation import account_identity, credentials, day, lesson_time, text, valid_password

bp = Blueprint("web", __name__)
UPLOAD_NAME = re.compile(r"(?:[0-9a-f]{36}|[0-9a-f]{48})\.[a-z0-9]+")


def get_student(sid):
    student = query("SELECT id,name,login,role FROM users WHERE id=? AND role='student'", (sid,), one=True)
    if not student:
        abort(404)
    return student


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if query("SELECT id FROM users WHERE role='teacher'", one=True):
        return redirect(url_for("web.login"))
    local = request.remote_addr in {"127.0.0.1", "::1"} and request.host.split(":")[0] in {"127.0.0.1", "localhost"}
    token_required = bool(current_app.config["SETUP_TOKEN"]) or not local
    if request.method == "POST":
        if token_required and (not current_app.config["SETUP_TOKEN"] or not hmac.compare_digest(
                current_app.config["SETUP_TOKEN"].encode(), request.form.get("setup_token", "").encode())):
            abort(403)
        name, login, password = credentials()
        password_hash = generate_password_hash(password)
        connection = get_db()
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT id FROM users WHERE role='teacher'").fetchone():
                abort(403)
            try:
                uid = connection.execute("INSERT INTO users(name,login,password,role) VALUES(?,?,?,'teacher')",
                                         (name, login, password_hash)).lastrowid
            except sqlite3.IntegrityError:
                abort(400, "Этот логин уже занят.")
        login_user(uid)
        flash("Кабинет готов. Добавьте первого ученика.", "success")
        return redirect(url_for("web.home"))
    return render_template("auth.html", setup=True, token_required=token_required)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if not query("SELECT id FROM users WHERE role='teacher'", one=True):
        return redirect(url_for("web.setup"))
    if g.user:
        return redirect(url_for("web.home"))
    if request.method == "POST":
        login_name = text("login", 64)
        password = request.form.get("password", "")
        if not 1 <= len(password) <= 128:
            abort(400, "Проверьте длину пароля.")
        reserve_login_attempt(login_name)
        user = query("SELECT * FROM users WHERE login=?", (login_name,), one=True)
        valid = check_password_hash(user["password"] if user else current_app.config["DUMMY_PASSWORD_HASH"], password)
        if user and valid:
            write("DELETE FROM login_attempts WHERE bucket=?", (login_buckets(login_name)[0],))
            login_user(user["id"])
            return redirect(url_for("web.home"))
        return render_template("auth.html", setup=False, login_error="Неверный логин или пароль.", login_value=login_name), 401
    return render_template("auth.html", setup=False)


@bp.post("/forgot-password")
def forgot_password():
    login_name = text("login", 64)
    reserve_login_attempt("reset:" + login_name)
    write("""INSERT OR IGNORE INTO password_reset_requests(student)
             SELECT id FROM users WHERE login=? AND role='student'""", (login_name,))
    flash("Если аккаунт ученика найден, преподавателю отправлен запрос на смену пароля. Свяжитесь с ним для получения нового пароля.", "success")
    return redirect(url_for("web.login"))


@bp.post("/logout")
def logout():
    if session.get("auth"):
        write("DELETE FROM auth_sessions WHERE token=?", (digest(session["auth"]),))
    session.clear()
    return redirect(url_for("web.login"))


@bp.get("/")
@auth()
def home():
    if g.user["role"] == "student":
        return dashboard(g.user["id"])
    students = query("""SELECT u.id,u.name,u.login,
        (SELECT COUNT(*) FROM homework h WHERE h.student=u.id) AS homework_count,
        (SELECT COUNT(*) FROM submissions s WHERE s.student=u.id AND COALESCE(s.grade,'')='') AS pending_count
        FROM users u WHERE role='student' ORDER BY name""")
    lessons = query("""SELECT lessons.*,users.name FROM lessons JOIN users ON users.id=lessons.student
                       WHERE day>=? AND status='scheduled' ORDER BY day,time""", (date.today().isoformat(),))
    pending = query("SELECT COUNT(*) AS n FROM submissions WHERE COALESCE(grade,'')=''", one=True)["n"]
    homework_count = query("SELECT COUNT(*) AS n FROM homework", one=True)["n"]
    return render_template("home.html", students=students, lessons=lessons,
                           pending=pending, homework_count=homework_count, page="home")


@bp.post("/add_student")
@auth("teacher")
def add_student():
    name, login, password = credentials()
    try:
        sid = write("INSERT INTO users(name,login,password,role) VALUES(?,?,?,'student')",
                    (name, login, generate_password_hash(password)))
    except sqlite3.IntegrityError:
        flash("Этот логин уже занят. Выберите другой.", "error")
        return redirect(url_for("web.home", _anchor="add-student"))
    flash("Ученик добавлен. Теперь можно назначить занятие или задание.", "success")
    return redirect(url_for("web.teacher_student", sid=sid))


@bp.get("/student/<int:sid>")
@auth("teacher")
def teacher_student(sid):
    return dashboard(sid)


@bp.route("/student/<int:sid>/edit", methods=["GET", "POST"])
@auth("teacher")
def edit_student(sid):
    student = get_student(sid)
    if request.method == "POST":
        name, login = account_identity()
        try:
            with get_db() as connection:
                updated = connection.execute(
                    "UPDATE users SET name=?,login=? WHERE id=? AND role='student'", (name, login, sid)
                ).rowcount
                if not updated:
                    abort(404)
        except sqlite3.IntegrityError:
            flash("Этот логин уже занят. Выберите другой.", "error")
            return render_template("edit_student.html", s={"id": sid, "name": name, "login": login}), 400
        flash("Данные ученика обновлены.", "success")
        return redirect(url_for("web.home", _anchor="students"))
    return render_template("edit_student.html", s=student)


@bp.route("/student/<int:sid>/delete", methods=["GET", "POST"])
@auth("teacher")
def delete_student(sid):
    student = get_student(sid)
    if request.method == "GET":
        return render_template("edit_student.html", s=student, deleting=True)

    with get_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        get_student(sid)
        files = query("""SELECT attachment AS name FROM homework WHERE student=?
                         UNION SELECT attachment FROM submissions WHERE student=?
                         UNION SELECT audio FROM submissions WHERE student=?""", (sid, sid, sid))
        for table in ("lessons", "homework", "submissions", "tests", "results", "password_reset_requests", "student_events"):
            connection.execute(f"DELETE FROM {table} WHERE student=?", (sid,))
        for table in ("auth_sessions", "dismissed_notifications"):
            connection.execute(f"DELETE FROM {table} WHERE user_id=?", (sid,))
        # Keep the ID reserved so stale links cannot target a future student.
        connection.execute("UPDATE users SET name=NULL,login=NULL,password=NULL,role='deleted' WHERE id=?", (sid,))
        unused = []
        for name in {name for row in files for name in attachment_keys(row["name"])}:
            if not UPLOAD_NAME.fullmatch(name or ""):
                continue
            referenced = query(
                """SELECT 1 FROM homework WHERE instr(' ' || attachment || ' ', ' ' || ? || ' ')
                   UNION ALL SELECT 1 FROM submissions WHERE instr(' ' || attachment || ' ', ' ' || ? || ' ') OR audio=?
                   UNION ALL SELECT 1 FROM materials WHERE instr(' ' || attachment || ' ', ' ' || ? || ' ') LIMIT 1""",
                (name, name, name, name), one=True,
            )
            if not referenced:
                unused.append(name)
                connection.execute("DELETE FROM attachment_names WHERE name=?", (name,))
    for name in unused:
        try:
            (current_app.config["DATA_DIR"] / "uploads" / name).unlink(missing_ok=True)
        except OSError:
            current_app.logger.exception("Could not remove an unreferenced student upload")
    flash("Ученик удалён.", "success")
    return redirect(url_for("web.home", _anchor="students"))


def dashboard(sid):
    student = get_student(sid)
    homework = query("SELECT * FROM homework WHERE student=? ORDER BY id DESC", (sid,))
    submissions = query("SELECT * FROM submissions WHERE student=? ORDER BY id DESC", (sid,))
    results = query("""SELECT results.*,tests.title FROM results JOIN tests ON tests.id=results.test
                       WHERE results.student=? ORDER BY results.id DESC""", (sid,))
    grouped = {item["id"]: [] for item in homework}
    for submission in submissions:
        if submission["homework"] in grouped:
            grouped[submission["homework"]].append(submission)
    completed = sum(bool(answers) for answers in grouped.values())
    passed_tests = {result["test"] for result in results}
    scored = [result for result in results if result["total"] > 0]
    average = round(sum(result["score"] / result["total"] for result in scored) / len(scored) * 100) if scored else None
    lessons = query("SELECT * FROM lessons WHERE student=? AND status='scheduled' ORDER BY day,time", (sid,))
    today = date.today().isoformat()
    upcoming = [lesson for lesson in lessons if lesson["day"] >= today]
    past = [lesson for lesson in lessons if lesson["day"] < today]
    from .features import topic_statistics
    return render_template("dashboard.html", s=student, teacher=g.user["role"] == "teacher",
                           answer_revision=answer_revision,
                           topic_stats=topic_statistics(sid),
                           cancelled_lessons=query("SELECT * FROM lessons WHERE student=? AND status='cancelled' ORDER BY day DESC,time", (sid,)),
                           hw=homework, grouped=grouped, results=results, average=average, passed_tests=passed_tests,
                           completed=completed,
                           lessons=upcoming, past_lessons=past,
                           tests=query("SELECT * FROM tests WHERE student=? ORDER BY id DESC", (sid,)), page="dashboard")


@bp.post("/student/<int:sid>/add/<kind>")
@auth("teacher")
def add(sid, kind):
    get_student(sid)
    title = text("title", 160)
    if kind == "lesson":
        lesson_day, at = day("day"), lesson_time()
        from .features import schedule_lessons
        schedule_lessons(sid, title, lesson_day, at)
        anchor = "schedule"
    elif kind == "homework":
        body, due = text("body", 10000), day("due", required=False)
        files = uploaded_files("attachment", MAX_FILES)
        topic = text("topic", 80, required=False)
        with get_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            get_student(sid)
            attachment = " ".join(save_attachments(connection, files))
            item_id = connection.execute("INSERT INTO homework(student,title,body,due,attachment,topic) VALUES(?,?,?,?,?,?)", (sid, title, body, due, attachment, topic)).lastrowid
            student_event(connection, sid, "homework", item_id, title)
        anchor = "homework"
    elif kind == "test":
        from .validation import questions as parse_questions
        questions = parse_questions()
        topic = text("topic", 80, required=False)
        with get_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            get_student(sid)
            item_id = connection.execute("INSERT INTO tests(student,title,questions,topic,due) VALUES(?,?,?,?,?)", (sid, title, json.dumps(questions, ensure_ascii=False), topic, day("due", required=False))).lastrowid
            student_event(connection, sid, "test", item_id, title)
        anchor = "tests"
    else:
        abort(404)
    flash("Изменения сохранены.", "success")
    return redirect(url_for("web.teacher_student", sid=sid, _anchor=anchor))


@bp.post("/student/<int:sid>/<kind>/<int:item_id>/deadline")
@auth("teacher")
def edit_deadline(sid, kind, item_id):
    get_student(sid)
    table = {"homework": "homework", "test": "tests"}.get(kind)
    if table is None:
        abort(404)
    due = day("due", required=False)
    with get_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        item = query(f"SELECT title,due FROM {table} WHERE id=? AND student=?", (item_id, sid), one=True)
        if not item:
            abort(404)
        if due != (item["due"] or ""):
            connection.execute(f"UPDATE {table} SET due=? WHERE id=? AND student=?", (due, item_id, sid))
            detail = f"Новый срок сдачи до {date.fromisoformat(due):%d.%m.%Y}" if due else "Срок сдачи снят."
            student_event(connection, sid, f"{kind}_edited", item_id, item["title"], detail)
    flash("Срок сдачи обновлён." if due else "Срок сдачи снят.", "success")
    return redirect(url_for("web.teacher_student", sid=sid,
                            _anchor=f"homework-{item_id}" if kind == "homework" else "tests"))


@bp.post("/submit/<int:hid>")
@auth("student")
def submit(hid):
    homework = query("SELECT id FROM homework WHERE id=? AND student=?", (hid, g.user["id"]), one=True)
    if not homework:
        abort(404)
    body = text("body", 10000, required=False)
    recordings = uploaded_files("audio", 1)
    files = uploaded_files("attachment", MAX_FILES - len(recordings))
    if not any((body, files, recordings)):
        abort(400, "Добавьте текст ответа, файл или голосовое сообщение.")
    with get_db() as connection:
        attachment = " ".join(save_attachments(connection, files))
        audio = save(recordings[0], AUDIO) if recordings else ""
        submitted = connection.execute(
            """INSERT INTO submissions(homework,student,body,attachment,audio)
               SELECT id,student,?,?,? FROM homework WHERE id=? AND student=?""",
            (body, attachment, audio, hid, g.user["id"]),
        ).rowcount
        if not submitted:
            abort(404)
    flash("Ответ отправлен преподавателю.", "success")
    return redirect(url_for("web.home", _anchor=f"homework-{hid}"))


def answer_revision(answer):
    return digest(json.dumps([answer["body"], answer["attachment"], answer["audio"]]))


@bp.route("/answer/<int:submission_id>/edit", methods=["GET", "POST"])
@auth("student")
def edit_answer(submission_id):
    uid = g.user["id"]
    scope = """SELECT s.*,h.title FROM submissions s JOIN homework h ON h.id=s.homework
               WHERE s.id=? AND s.student=? AND h.student=?"""
    args = (submission_id, uid, uid)
    if request.method == "GET":
        answer = query(scope, args, one=True)
        if not answer:
            abort(404)
        return render_template("edit_answer.html", answer=answer, revision=answer_revision(answer))

    body = text("body", 10000, required=False)
    recordings = uploaded_files("audio", 1)
    files = uploaded_files("attachment", MAX_FILES - len(recordings))
    removed = set(request.form.getlist("remove_attachment"))
    with get_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        answer = query(scope, args, one=True)
        if not answer:
            abort(404)
        if request.form.get("revision") != answer_revision(answer):
            abort(400, "Ответ уже изменился. Откройте форму заново.")
        kept = [key for key in attachment_keys(answer["attachment"]) if key not in removed]
        audio = "" if request.form.get("remove_audio") == "1" else (answer["audio"] or "")
        if audio and recordings:
            abort(400, "Отметьте текущую запись для удаления, чтобы заменить её.")
        if len(kept) + len(files) + bool(audio or recordings) > MAX_FILES:
            abort(400, "Можно прикрепить до трёх файлов, включая голосовую запись.")
        if not any((body, kept, files, audio, recordings)):
            abort(400, "Добавьте текст ответа, файл или голосовое сообщение.")
        attachment = " ".join(kept + save_attachments(connection, files))
        if recordings:
            audio = save(recordings[0], AUDIO)
        changed = (body, attachment, audio) != tuple(answer[field] or "" for field in ("body", "attachment", "audio"))
        if changed:
            connection.execute("UPDATE submissions SET body=?,attachment=?,audio=?,grade='',feedback='' WHERE id=?",
                               (body, attachment, audio, submission_id))
            connection.execute("DELETE FROM dismissed_notifications WHERE key=?", (f"answer:{submission_id}",))
    flash("Ответ обновлён и отправлен на проверку." if changed else "Ответ сохранён.", "success")
    return redirect(url_for("web.home", _anchor=f"homework-{answer['homework']}"))


@bp.post("/grade/<int:submission_id>")
@auth("teacher")
def grade(submission_id):
    grade_value = request.form.get("grade", "").strip()
    if grade_value not in {"2", "3", "4", "5"}:
        abort(400, "Введите целую оценку от 2 до 5.")
    feedback = text("feedback", 5000, required=False)
    with get_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        submission = query("SELECT * FROM submissions WHERE id=?", (submission_id,), one=True)
        if not submission:
            abort(404)
        revision = request.form.get("revision")
        if revision is not None and revision != answer_revision(submission):
            abort(400, "Ученик изменил ответ. Откройте его заново перед проверкой.")
        connection.execute("UPDATE submissions SET grade=?,feedback=? WHERE id=?", (grade_value, feedback, submission_id))
        homework = query("SELECT title FROM homework WHERE id=?", (submission["homework"],), one=True)
        if homework and (submission["grade"], submission["feedback"] or "") != (grade_value, feedback):
            detail = f"Оценка: {grade_value}" + (" · Есть комментарий преподавателя" if feedback else "")
            student_event(connection, submission["student"], "review", submission["homework"], homework["title"], detail)
    flash("Оценка и комментарий сохранены.", "success")
    return redirect(url_for("web.teacher_student", sid=submission["student"], _anchor=f"homework-{submission['homework']}"))


@bp.route("/test/<int:tid>", methods=["GET", "POST"])
@auth("student")
def test(tid):
    uid = g.user["id"]
    if request.method == "POST":
        with get_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            test_record = query("SELECT * FROM tests WHERE id=? AND student=?", (tid, uid), one=True)
            if not test_record:
                abort(404)
            payload = test_record["questions"]
            revision = request.form.get("revision")
            if revision is not None and revision != digest(payload):
                abort(400, "Преподаватель изменил вопросы. Откройте тест заново.")
            questions = json.loads(payload)
            answers = [request.form.get(f"a{i}", "") for i in range(len(questions))]
            if any(answer not in {"0", "1", "2", "3"} for answer in answers):
                abort(400, "Ответьте на каждый вопрос теста.")
            score = sum(int(answer) == question["correct"] for answer, question in zip(answers, questions))
            result_id = connection.execute(
                """INSERT INTO results(test,student,score,total,answers,created,questions_snapshot)
                   VALUES(?,?,?,?,?,datetime('now'),?)""",
                (tid, uid, score, len(questions), json.dumps(answers), payload),
            ).lastrowid
        return redirect(url_for("web.test_result", result_id=result_id))
    test_record = query("SELECT * FROM tests WHERE id=? AND student=?", (tid, uid), one=True)
    if not test_record:
        abort(404)
    return render_template("test.html", t=test_record, questions=json.loads(test_record["questions"]),
                           revision=digest(test_record["questions"]), page="dashboard")


@bp.get("/result/<int:result_id>")
@auth("student")
def test_result(result_id):
    result = query("SELECT * FROM results WHERE id=? AND student=?", (result_id, g.user["id"]), one=True)
    if not result:
        abort(404)
    test_record = query("SELECT * FROM tests WHERE id=? AND student=?", (result["test"], g.user["id"]), one=True)
    if not test_record:
        abort(404)
    return render_template("result.html", result=result, t=test_record,
                           questions=json.loads(result["questions_snapshot"] or test_record["questions"]), answers=json.loads(result["answers"]), page="dashboard")


@bp.get("/media/<name>")
@auth()
def media(name):
    if not UPLOAD_NAME.fullmatch(name):
        abort(404)
    args = (name, name, name)
    condition, student_args = ("", ()) if g.user["role"] == "teacher" else (" AND student=?", (g.user["id"],))
    contains_file = "instr(' ' || attachment || ' ', ' ' || ? || ' ')"
    owned = query(f"SELECT id FROM homework WHERE {contains_file}{condition}", (args[0],) + student_args, one=True)
    if not owned:
        owned = query(f"SELECT id FROM submissions WHERE ({contains_file} OR audio=?){condition}", args[1:] + student_args, one=True)
    if not owned and g.user["role"] == "teacher":
        owned = query(f"SELECT id FROM materials WHERE {contains_file}", (name,), one=True)
    if not owned:
        abort(404)
    ext = Path(name).suffix
    if ext not in MIMES:
        abort(404)
    original = query("SELECT original FROM attachment_names WHERE name=?", (name,), one=True)
    return send_from_directory(current_app.config["DATA_DIR"] / "uploads", name,
                               mimetype=MIMES[ext], as_attachment=ext in DOCUMENTS, conditional=True,
                               download_name=(original["original"] or name) if original else name)


@bp.route("/account", methods=["GET", "POST"])
@auth()
def account():
    if request.method == "POST":
        old_password = request.form.get("current_password", "")
        new_password = request.form.get("password", "")
        if len(old_password) > 128 or not valid_password(new_password):
            abort(400, "Новый пароль должен содержать от 6 до 128 символов, включая английские буквы и цифры.")
        reserve_login_attempt(g.user["login"])
        user = query("SELECT password FROM users WHERE id=?", (g.user["id"],), one=True)
        if not user["password"] or not check_password_hash(user["password"], old_password):
            flash("Текущий пароль указан неверно.", "error")
            return redirect(url_for("web.account"))
        with get_db() as connection:
            updated = connection.execute("UPDATE users SET password=? WHERE id=? AND role IN ('student','teacher')",
                                         (generate_password_hash(new_password), g.user["id"])).rowcount
            if not updated:
                abort(404)
            connection.execute("DELETE FROM auth_sessions WHERE user_id=?", (g.user["id"],))
            connection.execute("DELETE FROM login_attempts WHERE bucket=?", (login_buckets(g.user["login"])[0],))
        login_user(g.user["id"])
        flash("Пароль изменён. Остальные сеансы завершены.", "success")
        return redirect(url_for("web.account"))
    return render_template("account.html", page="account")


@bp.post("/student/<int:sid>/reset-password")
@auth("teacher")
def reset_student_password(sid):
    student = get_student(sid)
    password = request.form.get("password", "")
    if not valid_password(password):
        abort(400, "Пароль должен содержать от 6 до 128 символов, включая английские буквы и цифры.")
    with get_db() as connection:
        updated = connection.execute("UPDATE users SET password=? WHERE id=? AND role='student'",
                                     (generate_password_hash(password), sid)).rowcount
        if not updated:
            abort(404)
        connection.execute("DELETE FROM password_reset_requests WHERE student=?", (sid,))
        connection.execute("DELETE FROM auth_sessions WHERE user_id=?", (sid,))
        connection.execute("DELETE FROM login_attempts WHERE bucket=?", (login_buckets(student["login"])[0],))
    flash("Пароль ученика обновлён, его активные сеансы завершены.", "success")
    return redirect(url_for("web.teacher_student", sid=sid, _anchor="student-settings"))
