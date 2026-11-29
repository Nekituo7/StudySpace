"""Scheduling, reusable materials, in-app reminders and topic analytics."""
import json
from datetime import date, timedelta

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .db import get_db, query, student_event, write
from .routes import get_student
from .security import auth
from .uploads import MAX_FILES, attachment_keys, save_attachments, uploaded_files
from .validation import day, lesson_time, meeting_url, questions, text

bp = Blueprint("features", __name__)


def schedule_lessons(sid, title, start, at):
    try:
        count = int(request.form.get("repeat_count", "1"))
        if not 1 <= count <= 52:
            raise ValueError
        days = [(date.fromisoformat(start) + timedelta(weeks=i)).isoformat() for i in range(count)]
    except (ValueError, OverflowError):
        abort(400, "Количество еженедельных занятий: от 1 до 52.")
    link = meeting_url()
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        get_student(sid)
        for value in days:
            if connection.execute("SELECT id FROM lessons WHERE day=? AND time=? AND status='scheduled'", (value, at)).fetchone():
                abort(400, "На выбранное время уже назначено занятие. Вся серия не сохранена.")
        connection.executemany("INSERT INTO lessons(student,day,time,title,meeting_url) VALUES(?,?,?,?,?)", [(sid, value, at, title, link) for value in days])


@bp.post("/lesson/<int:lid>/<action>")
@auth("teacher")
def edit_lesson(lid, action):
    lesson = query("SELECT * FROM lessons WHERE id=?", (lid,), one=True)
    if not lesson:
        abort(404)
    get_student(lesson["student"])
    if action == "cancel":
        write("UPDATE lessons SET status='cancelled' WHERE id=?", (lid,))
        flash("Занятие отменено и сохранено в архиве.", "success")
    elif action == "update":
        title, value, at = text("title", 160), day("day"), lesson_time()
        link = meeting_url() if "meeting_url" in request.form else lesson["meeting_url"]
        with get_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT id FROM lessons WHERE day=? AND time=? AND status='scheduled' AND id<>?", (value, at, lid)).fetchone():
                abort(400, "Это время уже занято другим занятием.")
            connection.execute("UPDATE lessons SET title=?,day=?,time=?,meeting_url=?,status='scheduled' WHERE id=?", (title, value, at, link, lid))
        flash("Занятие сохранено. Изменено только выбранное занятие.", "success")
    else:
        abort(404)
    return redirect(url_for("web.teacher_student", sid=lesson["student"], _anchor="schedule"))


@bp.route("/library", methods=["GET", "POST"])
@auth("teacher")
def library():
    if request.method == "POST":
        kind = text("kind", 12)
        if kind not in {"homework", "test"}:
            abort(400)
        title, topic = text("title", 160), text("topic", 80, required=False)
        body = text("body", 10000) if kind == "homework" else ""
        payload = json.dumps(questions(), ensure_ascii=False) if kind == "test" else "[]"
        files = uploaded_files("attachment", MAX_FILES) if kind == "homework" else []
        with get_db() as connection:
            attachment = " ".join(save_attachments(connection, files))
            connection.execute("INSERT INTO materials(kind,title,body,questions,topic,attachment) VALUES(?,?,?,?,?,?)", (kind, title, body, payload, topic, attachment))
        flash("Материал добавлен в библиотеку.", "success")
        return redirect(url_for("features.library", kind=kind))
    term = request.args.get("q", "").strip()[:100]
    selected_kind = request.args.get("kind", "homework")
    if selected_kind not in {"homework", "test"}:
        selected_kind = "homework"
    materials = query("SELECT * FROM materials WHERE kind=? AND (instr(CASEFOLD(title), ?) > 0 OR instr(CASEFOLD(topic), ?) > 0) ORDER BY id DESC", (selected_kind, term.casefold(), term.casefold()))
    recipients = {}
    for row in query("SELECT DISTINCT source_material, u.id, u.name FROM (SELECT source_material,student FROM homework UNION ALL SELECT source_material,student FROM tests) a JOIN users u ON u.id=a.student WHERE source_material IS NOT NULL ORDER BY u.name"):
        recipients.setdefault(row["source_material"], []).append(row)
    return render_template("library.html", recipients=recipients, materials=materials, selected_kind=selected_kind, material_questions=json.loads, search_term=term, students=query("SELECT id,name FROM users WHERE role='student' ORDER BY name"), page="library")


@bp.route("/library/<int:item_id>/edit", methods=["GET", "POST"])
@bp.route("/student/<int:sid>/<kind>/<int:item_id>/edit", methods=["GET", "POST"])
@auth("teacher")
def edit_material(item_id, sid=None, kind=None):
    if sid is None:
        table, scope, args = "materials", "id=?", (item_id,)
    else:
        get_student(sid)
        table = {"homework": "homework", "test": "tests"}.get(kind)
        if table is None:
            abort(404)
        scope, args = "id=? AND student=?", (item_id, sid)
    item = query(f"SELECT * FROM {table} WHERE {scope}", args, one=True)
    if not item:
        abort(404)
    if sid is None:
        kind = item["kind"]
        back = url_for("features.library", kind=kind)
    else:
        back = url_for("web.teacher_student", sid=sid, _anchor=f"homework-{item_id}" if kind == "homework" else "tests")
    if request.method == "POST":
        updates = {"title": text("title", 160)}
        if sid is not None:
            updates["due"] = day("due", required=False)
        if kind == "test":
            updates["questions"] = json.dumps(questions(), ensure_ascii=False)
        else:
            updates["body"] = text("body", 10000)
            files = uploaded_files("attachment", MAX_FILES)
            removed = set(request.form.getlist("remove_attachment"))
        with get_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = query(f"SELECT * FROM {table} WHERE {scope}", args, one=True)
            if not current:
                abort(404)
            if kind == "homework" and (files or removed):
                kept = [key for key in attachment_keys(current["attachment"]) if key not in removed and "1" not in removed]
                if len(kept) + len(files) > MAX_FILES:
                    abort(400, "У задания может быть до трёх файлов. Отметьте лишние вложения для удаления.")
                updates["attachment"] = " ".join(kept + save_attachments(connection, files))
            if kind == "test" and json.loads(updates["questions"]) == json.loads(current["questions"]):
                del updates["questions"]
            changes = {field: value for field, value in updates.items() if value != (current[field] or "")}
            if changes:
                fields = ", ".join(f"{field}=?" for field in changes)
                connection.execute(f"UPDATE {table} SET {fields} WHERE {scope}", (*changes.values(), *args))
                if sid is not None:
                    student_event(connection, sid, f"{kind}_edited", item_id, updates["title"])
                else:
                    copies = "homework" if kind == "homework" else "tests"
                    connection.execute(f"UPDATE {copies} SET {fields} WHERE source_material=?", (*changes.values(), item_id))
                    for copy in query(f"SELECT id,student,title FROM {copies} WHERE source_material=?", (item_id,)):
                        student_event(connection, copy["student"], f"{kind}_edited", copy["id"], copy["title"])
        flash("Изменения сохранены.", "success")
        return redirect(back)
    question_list = json.loads(item["questions"]) if kind == "test" else []
    return render_template("edit_material.html", item=item, sid=sid, kind=kind, questions=question_list, back=back)


@bp.post("/library/save/<kind>/<int:item_id>")
@auth("teacher")
def save_material(kind, item_id):
    if kind not in {"homework", "test"}:
        abort(404)
    table = "homework" if kind == "homework" else "tests"
    with get_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        source = query(f"SELECT * FROM {table} WHERE id=?", (item_id,), one=True)
        if not source:
            abort(404)
        get_student(source["student"])
        existing = query("SELECT id FROM materials WHERE id=? AND kind=?", (source["source_material"], kind), one=True)
        if existing:
            flash("Материал уже есть в библиотеке.", "success")
        else:
            mid = connection.execute(
                "INSERT INTO materials(kind,title,body,questions,topic,attachment) VALUES(?,?,?,?,?,?)",
                (kind, source["title"], source["body"] if kind == "homework" else "",
                 source["questions"] if kind == "test" else "[]", source["topic"],
                 source["attachment"] if kind == "homework" else ""),
            ).lastrowid
            connection.execute(f"UPDATE {table} SET source_material=? WHERE id=?", (mid, item_id))
            flash("Копия сохранена в библиотеке.", "success")
    return redirect(url_for("features.library", kind=kind))


@bp.post("/library/<int:mid>/assign")
@auth("teacher")
def assign_material(mid):
    try:
        student_ids = list(dict.fromkeys(int(value) for value in request.form.getlist("student")))
        if not student_ids or any(not 0 < sid < 2**63 for sid in student_ids):
            raise ValueError
    except ValueError:
        abort(400, "Выберите хотя бы одного ученика.")
    due = day("due", required=False)
    assigned = 0
    with get_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        material = query("SELECT * FROM materials WHERE id=?", (mid,), one=True)
        if not material:
            abort(404)
        for sid in student_ids:
            get_student(sid)
        kind = material["kind"]
        table = "homework" if kind == "homework" else "tests"
        existing = {row["student"] for row in query(f"SELECT student FROM {table} WHERE source_material=?", (mid,))}
        for sid in student_ids:
            if sid in existing:
                continue
            if kind == "homework":
                item_id = connection.execute("INSERT INTO homework(student,title,body,due,attachment,topic,source_material) VALUES(?,?,?,?,?,?,?)", (sid, material["title"], material["body"], due, material["attachment"], material["topic"], mid)).lastrowid
            else:
                item_id = connection.execute("INSERT INTO tests(student,title,questions,topic,due,source_material) VALUES(?,?,?,?,?,?)", (sid, material["title"], material["questions"], material["topic"], due, mid)).lastrowid
            student_event(connection, sid, kind, item_id, material["title"])
            assigned += 1
    skipped = len(student_ids) - assigned
    message = f"Материал назначен. Учеников: {assigned}." if assigned else "Материал уже назначен выбранным ученикам."
    if assigned and skipped:
        message += f" Уже получили материал: {skipped}."
    flash(message, "success")
    if assigned == len(student_ids) == 1:
        return redirect(url_for("web.teacher_student", sid=student_ids[0], _anchor="homework" if kind == "homework" else "tests"))
    return redirect(url_for("features.library", kind=kind))


@bp.post("/library/<int:mid>/delete")
@auth("teacher")
def delete_material(mid):
    material = query("SELECT kind FROM materials WHERE id=?", (mid,), one=True)
    if not material:
        abort(404)
    write("DELETE FROM materials WHERE id=?", (mid,))
    flash("Материал удалён из библиотеки. Выданные копии остались у учеников.", "success")
    return redirect(url_for("features.library", kind=material["kind"]))


def notification_items():
    if not g.get("user"):
        return []
    uid, teacher = g.user["id"], g.user["role"] == "teacher"
    today = date.today()
    end = (today + timedelta(days=2)).isoformat()
    items = []
    scope = "" if teacher else " AND l.student=?"
    args = (today.isoformat(), end) + (() if teacher else (uid,))
    for row in query("SELECT l.*,u.name FROM lessons l JOIN users u ON u.id=l.student WHERE l.status='scheduled' AND l.day BETWEEN ? AND ?" + scope + " ORDER BY l.day,l.time", args):
        link = url_for("web.teacher_student", sid=row["student"], _anchor="schedule") if teacher else url_for("web.home", _anchor="schedule")
        items.append({"key": f"lesson:{row['id']}:{row['day']}:{row['time']}:{today}", "title": row["title"], "detail": f"{row['day']} · {row['time']} · {row['name']}", "url": link, "kind": "Занятие в ближайшие 2 дня"})
    if teacher:
        for row in query("SELECT r.id,r.student,u.name,u.login FROM password_reset_requests r JOIN users u ON u.id=r.student ORDER BY r.id DESC"):
            items.append({"key": f"reset:{row['id']}", "title": "Нужно поменять пароль ученику", "detail": f"{row['name']} · @{row['login']}", "url": url_for("web.teacher_student", sid=row["student"], _anchor="student-settings"), "kind": "Восстановление доступа"})
        for row in query("SELECT s.id,s.student,s.homework,h.title,u.name FROM submissions s JOIN homework h ON h.id=s.homework JOIN users u ON u.id=s.student WHERE COALESCE(s.grade,'')='' ORDER BY s.id DESC"):
            items.append({"key": f"answer:{row['id']}", "title": row["title"], "detail": row["name"], "url": url_for("web.teacher_student", sid=row["student"], _anchor=f"homework-{row['homework']}"), "kind": "Новый ответ на проверку"})
        for row in query("""SELECT r.id,r.score,r.total,t.title,u.id student,u.name
                            FROM results r JOIN tests t ON t.id=r.test JOIN users u ON u.id=r.student
                            ORDER BY r.id DESC"""):
            items.append({"key": f"test-result:{row['id']}", "title": row["title"],
                          "detail": f"{row['name']} · {row['score']} из {row['total']}",
                          "url": url_for("web.teacher_student", sid=row["student"], _anchor="tests"),
                          "kind": "Ученик прошёл тест"})
    else:
        event_labels = {
            "homework": "Новое домашнее задание", "test": "Новый тест", "review": "Домашнее задание проверено",
            "homework_edited": "Домашнее задание изменено", "test_edited": "Тест изменён",
        }
        for row in query("SELECT * FROM student_events WHERE student=? ORDER BY id DESC", (uid,)):
            link = (url_for("web.test", tid=row["item"]) if row["kind"] in {"test", "test_edited"}
                    else url_for("web.home", _anchor=f"homework-{row['item']}"))
            items.append({"key": f"student-event:{row['id']}", "title": row["title"], "detail": row["detail"],
                          "url": link, "kind": event_labels[row["kind"]]})
        for row in query("SELECT h.* FROM homework h WHERE h.student=? AND h.due<>'' AND h.due<=? AND NOT EXISTS(SELECT 1 FROM submissions s WHERE s.homework=h.id AND s.student=?) ORDER BY h.due", (uid, end, uid)):
            items.append({"key": f"due:{row['id']}:{row['due']}:{today}", "title": row["title"], "detail": f"Сдать до {row['due']}", "url": url_for("web.home", _anchor=f"homework-{row['id']}"), "kind": "Срок прошёл" if row["due"] < today.isoformat() else "Скоро срок сдачи"})
        for row in query("""SELECT t.id,t.title,t.due FROM tests t
                            WHERE t.student=? AND t.due<>'' AND t.due<=?
                            AND NOT EXISTS(SELECT 1 FROM results r WHERE r.test=t.id AND r.student=t.student)
                            ORDER BY t.due""", (uid, end)):
            overdue = row["due"] < today.isoformat()
            items.append({"key": f"test-due:{row['id']}:{row['due']}:{today}", "title": row["title"],
                          "detail": f"Сдать до {row['due']}", "url": url_for("web.test", tid=row["id"]),
                          "kind": "Срок теста прошёл" if overdue else "Скоро срок сдачи теста"})
    dismissed = {r["key"] for r in query("SELECT key FROM dismissed_notifications WHERE user_id=?", (uid,))}
    return [item for item in items if item["key"] not in dismissed]


@bp.get("/notifications/updates")
def notification_updates():
    if not g.user:
        return jsonify(error="authentication_required"), 401
    return notification_response(notification_items(), include_list=request.args.get("list") == "1")


def notification_response(items, include_list):
    result = {"count": len(items)}
    if include_list:
        g.notification_count = result["count"]
        result["html"] = render_template("notification_list.html", items=items)
    return jsonify(result)


@bp.route("/notifications", methods=["GET", "POST"])
@auth()
def notifications():
    if request.method == "POST":
        key = request.form.get("key", "")
        uid = g.user["id"]
        with get_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if g.user["role"] == "student":
                get_student(uid)
            items = notification_items()
            selected = items if key == "all" else [item for item in items if item["key"] == key]
            if not selected and key != "all" and not query(
                "SELECT 1 FROM dismissed_notifications WHERE user_id=? AND key=?", (uid, key), one=True,
            ):
                abort(404)
            connection.executemany("INSERT OR IGNORE INTO dismissed_notifications(user_id,key) VALUES(?,?)", [(uid, item["key"]) for item in selected])
        if request.accept_mimetypes.best_match(["text/html", "application/json"]) == "application/json":
            return notification_response(notification_items(), include_list=True)
        return redirect(url_for("features.notifications"))
    items = notification_items()
    g.notification_count = len(items)
    return render_template("notifications.html", items=items, page="notifications")


def topic_statistics(sid):
    topics = {}
    for row in query("SELECT h.topic,h.title,EXISTS(SELECT 1 FROM submissions s WHERE s.homework=h.id AND s.student=h.student) AS completed FROM homework h WHERE h.student=?", (sid,)):
        topic = row["topic"] or row["title"] or "Без темы"
        entry = topics.setdefault(topic, {"topic": topic, "assigned": 0, "completed": 0, "attempts": 0, "scores": [], "tests": 0, "passed": 0})
        entry["assigned"] += 1
        entry["completed"] += row["completed"]
    for row in query("""SELECT t.topic,t.title,EXISTS(
                        SELECT 1 FROM results r WHERE r.test=t.id AND r.student=t.student
                        ) AS passed FROM tests t WHERE t.student=?""", (sid,)):
        topic = row["topic"] or row["title"] or "Без темы"
        entry = topics.setdefault(topic, {"topic": topic, "assigned": 0, "completed": 0, "attempts": 0, "scores": [], "tests": 0, "passed": 0})
        entry["tests"] += 1
        entry["passed"] += row["passed"]
    for row in query("SELECT t.topic,t.title,r.score,r.total FROM results r JOIN tests t ON t.id=r.test WHERE r.student=? AND t.student=? AND r.total>0", (sid, sid)):
        topic = row["topic"] or row["title"] or "Без темы"
        entry = topics.setdefault(topic, {"topic": topic, "assigned": 0, "completed": 0, "attempts": 0, "scores": [], "tests": 0, "passed": 0})
        entry["attempts"] += 1
        entry["scores"].append(row["score"] / row["total"] * 100)
    for entry in topics.values():
        entry["average"] = round(sum(entry["scores"]) / len(entry["scores"])) if entry["scores"] else None
        entry["completion"] = round(entry["completed"] / entry["assigned"] * 100) if entry["assigned"] else 0
    return sorted(topics.values(), key=lambda item: item["topic"].casefold())
