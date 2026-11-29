import io
import os
import tempfile
import time
import unittest
from pathlib import Path

import test_app
from studyspace_app import create_app
from studyspace_app.db import automatic_backup, backup, query, write
from studyspace_app.features import topic_statistics


class FeatureTests(unittest.TestCase):
    setUp = test_app.ClassroomTests.setUp
    token = test_app.ClassroomTests.token
    post = test_app.ClassroomTests.post
    login = test_app.ClassroomTests.login
    add_homework = test_app.ClassroomTests.add_homework
    add_test = test_app.ClassroomTests.add_test

    def test_unicode_library_search_and_chronological_answers(self):
        self.post(self.teacher, "/library", kind="homework", title="Вот такой", topic="Грамматика", body="Материал")
        for term in ("вот", "ВОТ", "Вот", "грамматика", "ГРАММАТИКА"):
            with self.subTest(term=term):
                page = self.teacher.get("/library", query_string={"q": term}).get_data(as_text=True)
                self.assertIn('<h2>Вот такой</h2>', page)
        homework = self.add_homework()
        self.post(self.anna, f"/submit/{homework['id']}", body="first-answer")
        self.post(self.anna, f"/submit/{homework['id']}", body="second-answer")
        for client, path in ((self.anna, "/"), (self.teacher, f"/student/{self.anna_id}")):
            page = client.get(path).get_data(as_text=True)
            self.assertLess(page.index("Ответ 1"), page.index("Ответ 2"))
            self.assertLess(page.index("first-answer"), page.index("second-answer"))

    def test_assign_material_to_multiple_students_atomically(self):
        for kind in ("homework", "test"):
            with self.app.app_context():
                mid = write("INSERT INTO materials(kind,title,body,questions) VALUES(?,?,?,?)", (kind, "Shared", "Practice", "[]"))
            path = f"/library/{mid}/assign"
            self.assertEqual(self.post(self.teacher, path).status_code, 400)
            self.assertEqual(self.post(self.teacher, path, student=[str(self.anna_id), "999999"]).status_code, 404)
            with self.app.app_context():
                self.assertEqual(query(f"SELECT COUNT(*) n FROM { 'homework' if kind == 'homework' else 'tests'} WHERE title='Shared'", one=True)["n"], 0)
            self.assertEqual(self.post(self.teacher, path, student=[str(self.anna_id), str(self.boris_id), str(self.anna_id)], due="2027-02-03").status_code, 302)
            with self.app.app_context():
                rows = query(f"SELECT student FROM { 'homework' if kind == 'homework' else 'tests'} WHERE title='Shared'")
                self.assertEqual(sorted(row["student"] for row in rows), sorted([self.anna_id, self.boris_id]))
                table = "homework" if kind == "homework" else "tests"
                assigned = query(f"SELECT due,source_material FROM {table} WHERE title='Shared'")
                self.assertTrue(all(row["due"] == "2027-02-03" and row["source_material"] == mid for row in assigned))
            page = self.teacher.get("/library", query_string={"kind": kind}).get_data(as_text=True)
            self.assertIn("Уже назначено", page)
            self.assertIn(f'/student/{self.anna_id}#', page)
            self.assertIn(f'/student/{self.boris_id}#', page)
            self.assertIn("03.02.2027", self.anna.get("/").get_data(as_text=True))

    def test_edit_material_and_notify_both_roles(self):
        homework = self.add_homework()
        hid = homework["id"]
        tid = self.add_test()
        edit_test = f"/student/{self.anna_id}/test/{tid}/edit"
        self.assertEqual(self.anna.get(edit_test).status_code, 403)
        self.assertIn("Новое домашнее задание", self.anna.get("/notifications").get_data(as_text=True))
        self.assertIn("Новый тест", self.anna.get("/notifications").get_data(as_text=True))
        self.assertNotIn("Новый тест", self.boris.get("/notifications").get_data(as_text=True))
        response = self.anna.get(f"/test/{tid}").get_data(as_text=True)
        revision = response.split('name="revision" value="')[1].split('"')[0]
        attempt = self.post(self.anna, f"/test/{tid}", a0="0", revision=revision)
        self.assertEqual(attempt.status_code, 302)
        original = self.anna.get(attempt.location).get_data(as_text=True)
        self.assertIn("Правильный ответ №", original)
        self.assertIn("Ученик прошёл тест", self.teacher.get("/notifications").get_data(as_text=True))
        self.assertIn("Тест пройден", self.anna.get("/").get_data(as_text=True))
        self.assertEqual(self.post(self.teacher, edit_test, title="Edited test", q1="New question",
                                  o1_0="A", o1_1="B", o1_2="C", o1_3="D", c1="1").status_code, 302)
        self.assertEqual(self.post(self.anna, f"/test/{tid}", a0="0", revision=revision).status_code, 400)
        self.assertNotIn("New question", self.anna.get(attempt.location).get_data(as_text=True))
        self.assertEqual(self.post(self.teacher, f"/student/{self.anna_id}/homework/{hid}/edit",
                                  title="Edited homework", body="Updated instructions").status_code, 302)
        self.assertIn("Updated instructions", self.anna.get("/").get_data(as_text=True))
        self.post(self.anna, f"/submit/{hid}", body="Ready for review")
        self.assertIn("Новый ответ на проверку", self.teacher.get("/notifications").get_data(as_text=True))
        with self.app.app_context():
            submission = query("SELECT id FROM submissions", one=True)["id"]
        self.post(self.teacher, f"/grade/{submission}", grade="5", feedback="Well done")
        notices = self.anna.get("/notifications").get_data(as_text=True)
        self.assertIn("Домашнее задание проверено", notices)
        self.assertIn("Оценка: 5 · Есть комментарий преподавателя", notices)
        self.assertIn("Домашнее задание изменено", notices)
        self.assertIn("Edited homework", notices)
        self.assertIn("Тест изменён", notices)
        self.assertIn("Edited test", notices)
        self.assertNotIn("Edited test", self.boris.get("/notifications").get_data(as_text=True))
        self.assertNotIn("Edited homework", self.boris.get("/notifications").get_data(as_text=True))

        self.post(self.anna, "/notifications", key="all")
        self.assertEqual(self.post(self.teacher, edit_test, title="Edited test", q1="New question",
                                  o1_0="A", o1_1="B", o1_2="C", o1_3="D", c1="1").status_code, 302)
        self.assertEqual(self.anna.get("/notifications/updates").json, {"count": 0})
        deadline = f"/student/{self.anna_id}/test/{tid}/deadline"
        for _ in range(2):
            self.assertEqual(self.post(self.teacher, deadline, due="2099-02-03").status_code, 302)
        updated = self.anna.get("/notifications/updates?list=1").json
        self.assertEqual(updated["count"], 1)
        self.assertIn("03.02.2099", updated["html"])
        self.assertIn(f'href="/test/{tid}"', updated["html"])

    def test_lesson_link_and_library_editor(self):
        link = "https://telemost.yandex.ru/j/example"
        path = f"/student/{self.anna_id}/add/lesson"
        fields = dict(title="Lesson", day="2099-01-01", time="12:00")
        self.assertEqual(self.post(self.teacher, path, **fields, meeting_url="ftp://example.org/").status_code, 400)
        self.assertEqual(self.post(self.teacher, path, **fields, meeting_url=link).status_code, 302)
        self.assertIn(link, self.anna.get("/").get_data(as_text=True))
        self.assertNotIn(link, self.boris.get("/").get_data(as_text=True))
        self.assertEqual(self.post(self.teacher, "/library", kind="homework", title="Library", body="Original").status_code, 302)
        with self.app.app_context():
            mid = query("SELECT id FROM materials", one=True)["id"]
        editor = f"/library/{mid}/edit"
        self.assertEqual(self.teacher.get(editor).status_code, 200)
        self.assertEqual(self.post(self.teacher, editor, title="Updated", body="New body").status_code, 302)
        page = self.teacher.get("/library").get_data(as_text=True)
        self.assertIn("New body", page)
        self.assertIn("Выбрать учеников", page)
        self.assertNotIn("data-confirm", page)

    def schedule(self, **extra):
        fields = dict(title="Conversation", day="2027-01-04", time="15:30", repeat_count="3")
        fields.update(extra)
        return self.post(self.teacher, f"/student/{self.anna_id}/add/lesson", **fields)

    def test_series_conflicts_edit_cancel_restore_and_student_permissions(self):
        self.assertEqual(self.schedule().status_code, 302)
        self.assertEqual(self.schedule(day="2026-12-28").status_code, 400)
        self.assertEqual(self.schedule(repeat_count="53", day="2028-01-01").status_code, 400)
        with self.app.app_context():
            rows = query("SELECT * FROM lessons ORDER BY day")
            self.assertEqual([r["day"] for r in rows], ["2027-01-04", "2027-01-11", "2027-01-18"])
            lid = rows[0]["id"]
        self.assertEqual(self.post(self.anna, f"/lesson/{lid}/cancel").status_code, 403)
        self.assertEqual(self.post(self.teacher, f"/lesson/{lid}/update", title="Updated", day="2027-01-11", time="15:30").status_code, 400)
        self.assertEqual(self.post(self.teacher, f"/lesson/{lid}/cancel").status_code, 302)
        with self.app.app_context():
            self.assertEqual(query("SELECT status FROM lessons WHERE id=?", (lid,), one=True)["status"], "cancelled")
        self.assertEqual(self.post(self.teacher, f"/lesson/{lid}/update", title="Updated", day="2027-01-05", time="16:00").status_code, 302)
        with self.app.app_context():
            self.assertEqual(query("SELECT COUNT(*) n FROM lessons WHERE status='scheduled'", one=True)["n"], 3)
        self.assertEqual(self.teacher.get(f"/student/{self.anna_id}").status_code, 200)

    def test_library_private_file_assignments_search_and_independent_copies(self):
        response = self.post(self.teacher, "/library", kind="homework", title="Reading", topic="Grammar", body="Read this",
                             attachment=(io.BytesIO(test_app.PDF), "reading.pdf"))
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            material = dict(query("SELECT * FROM materials", one=True))
        with self.teacher.get(f"/media/{material['attachment']}") as response:
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.anna.get(f"/media/{material['attachment']}").status_code, 404)
        self.assertEqual(self.post(self.teacher, f"/library/{material['id']}/assign", student=self.anna_id, due="2027-01-01").status_code, 302)
        self.assertEqual(self.boris.get(f"/media/{material['attachment']}").status_code, 404)
        self.assertEqual(self.post(self.teacher, f"/library/{material['id']}/assign", student=self.boris_id, due="").status_code, 302)
        self.assertEqual(self.teacher.get("/library?q=Grammar").status_code, 200)
        self.assertIn(b"Reading", self.teacher.get("/library?q=Grammar").data)
        self.assertNotIn(b"Reading", self.teacher.get("/library?q=NoSuchTopic").data)
        self.assertEqual(self.anna.get("/library").status_code, 403)
        self.assertEqual(self.post(self.anna, f"/library/{material['id']}/assign", student=self.boris_id).status_code, 403)
        self.assertEqual(self.post(self.teacher, f"/library/{material['id']}/delete").status_code, 302)
        with self.app.app_context():
            self.assertEqual(len(query("SELECT id FROM homework")), 2)
        with self.anna.get(f"/media/{material['attachment']}") as response:
            self.assertEqual(response.status_code, 200)

    def test_library_edits_update_linked_copies_and_notify_each_recipient(self):
        original_test = dict(title="Library test", q1="Original question", o1_0="A", o1_1="B", o1_2="C", o1_3="D", c1="0")
        self.assertEqual(self.post(self.teacher, "/library", kind="test", **original_test).status_code, 302)
        self.assertEqual(self.post(self.teacher, "/library", kind="homework", title="Reading", body="Original exercise").status_code, 302)
        with self.app.app_context():
            materials = {row["kind"]: row["id"] for row in query("SELECT id,kind FROM materials")}
        self.add_homework()  # A separate assignment must not be updated.
        for mid in materials.values():
            result = self.post(self.teacher, f"/library/{mid}/assign", student=[self.anna_id, self.boris_id], due="2099-01-01")
            self.assertEqual(result.status_code, 302)
        with self.app.app_context():
            anna_test = query("SELECT id FROM tests WHERE student=?", (self.anna_id,), one=True)["id"]
        attempt = self.post(self.anna, f"/test/{anna_test}", a0="0")
        for client in (self.anna, self.boris):
            self.post(client, "/notifications", key="all")
        for _ in range(2):
            self.assertEqual(self.post(self.teacher, f"/library/{materials['homework']}/edit",
                                      title="Updated homework", body="Updated exercise").status_code, 302)
            changed_test = {**original_test, "q1": "Updated question"}
            self.assertEqual(self.post(self.teacher, f"/library/{materials['test']}/edit", **changed_test).status_code, 302)
        for student, client in ((self.anna_id, self.anna), (self.boris_id, self.boris)):
            with self.app.app_context():
                tid = query("SELECT id FROM tests WHERE student=?", (student,), one=True)["id"]
                homework = query("SELECT * FROM homework WHERE student=? AND source_material=?", (student, materials["homework"]), one=True)
                self.assertEqual((homework["body"], homework["due"]), ("Updated exercise", "2099-01-01"))
            notices = client.get("/notifications/updates?list=1").json
            self.assertEqual(notices["count"], 2)
            self.assertIn(f'href="/#homework-{homework["id"]}"', notices["html"])
            self.assertIn(f'href="/test/{tid}"', notices["html"])
            self.assertIn(b"Updated question", client.get(f"/test/{tid}").data)
        self.assertIn(b"Original question", self.anna.get(attempt.location).data)
        self.assertIn(b"Read and explain", self.anna.get("/").data)

    def test_save_existing_homework_and_test_to_library(self):
        homework = self.add_homework()
        tid = self.add_test()
        for kind, item_id in (("homework", homework["id"]), ("test", tid)):
            self.assertEqual(self.post(self.teacher, f"/library/save/{kind}/{item_id}").status_code, 302)
        self.assertEqual(self.teacher.get("/library").status_code, 200)
        with self.app.app_context():
            self.assertEqual(len(query("SELECT * FROM materials")), 2)

    def test_topic_graph_uses_real_results_and_counts_homework_once(self):
        self.assertEqual(self.post(self.teacher, "/library", kind="test", title="Grammar test", topic="Grammar",
                                   q1="Question", o1_0="A", o1_1="B", o1_2="C", o1_3="D", c1="0").status_code, 302)
        with self.app.app_context():
            mid = query("SELECT id FROM materials", one=True)["id"]
        self.post(self.teacher, f"/library/{mid}/assign", student=self.anna_id)
        with self.app.app_context():
            tid = query("SELECT id FROM tests", one=True)["id"]
        self.post(self.anna, f"/test/{tid}", a0="0")
        self.post(self.anna, f"/test/{tid}", a0="1")
        homework = self.add_homework()
        with self.app.app_context():
            write("UPDATE homework SET topic='Grammar'")
        self.post(self.anna, f"/submit/{homework['id']}", body="One")
        self.post(self.anna, f"/submit/{homework['id']}", body="Two")
        with self.app.app_context():
            stats = topic_statistics(self.anna_id)[0]
            self.assertEqual((stats["average"], stats["attempts"], stats["completed"], stats["assigned"]), (50, 2, 1, 1))
            self.assertEqual(topic_statistics(self.boris_id), [])
            self.assertTrue(query("SELECT created FROM results", one=True)["created"])
        self.assertIn(b"topic-chart", self.anna.get("/").data)

    def test_notifications_are_role_scoped_dismissible_and_persistent(self):
        homework = self.add_homework()
        with self.app.app_context():
            write("UPDATE homework SET due='2020-01-01'")
        self.assertIn(b"Reading practice", self.anna.get("/notifications").data)
        self.assertNotIn(b"Reading practice", self.boris.get("/notifications").data)
        self.assertEqual(self.post(self.boris, "/notifications", key="due:foreign").status_code, 404)
        self.post(self.anna, "/notifications", key="all")
        self.assertNotIn(b"Reading practice", self.anna.get("/notifications").data)
        self.post(self.anna, f"/submit/{homework['id']}", body="Ready")
        self.assertIn(b"Reading practice", self.teacher.get("/notifications").data)
        self.assertNotIn(b"Reading practice", self.boris.get("/notifications").data)
        self.post(self.teacher, "/notifications", key="all")
        self.assertNotIn(b"Reading practice", self.teacher.get("/notifications").data)
        self.assertEqual(self.teacher.post("/notifications", data={"key": "all"}).status_code, 400)

    def test_notification_updates_are_private_and_do_not_extend_idle_session(self):
        path = "/notifications/updates"
        self.assertEqual(self.app.test_client().get(path).status_code, 401)
        self.assertEqual(self.anna.get(path).json, {"count": 0})
        self.add_homework()
        self.assertEqual(self.anna.get(path).json, {"count": 1})
        self.assertEqual(self.boris.get(path).json, {"count": 0})
        with self.app.app_context():
            touched = int(time.time()) - 30
            write("UPDATE auth_sessions SET touched=? WHERE user_id=?", (touched, self.anna_id))
        response = self.anna.get(path, query_string={"list": "1"})
        self.assertEqual(response.json["count"], 1)
        self.assertIn("Reading practice", response.json["html"])
        self.assertIn('action="/notifications"', response.json["html"])
        self.assertIn(self.token(self.anna), response.json["html"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertNotIn("Set-Cookie", response.headers)
        with self.app.app_context():
            self.assertEqual(query("SELECT touched FROM auth_sessions WHERE user_id=?", (self.anna_id,), one=True)[0], touched)
        self.post(self.anna, "/notifications", key="all")
        self.assertEqual(self.anna.get(path).json, {"count": 0})

    def test_mark_read_returns_updated_list_for_fetch(self):
        self.add_homework()
        with self.app.app_context():
            event = query("SELECT id FROM student_events WHERE student=?", (self.anna_id,), one=True)["id"]
        path = "/notifications"
        data = {"csrf": self.token(self.anna), "key": f"student-event:{event}"}
        headers = {"Accept": "application/json"}
        self.assertEqual(self.boris.post(path, data={**data, "csrf": self.token(self.boris)}, headers=headers).status_code, 404)
        self.assertEqual(self.anna.post(path, data={"key": "all"}, headers=headers).status_code, 400)
        for key in (data["key"], data["key"], "all"):
            response = self.anna.post(path, data={**data, "key": key}, headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json["count"], 0)
            self.assertIn("Непрочитанных напоминаний пока нет.", response.json["html"])

    def test_automatic_backups_interval_retention_and_manual_copy(self):
        with self.app.app_context():
            manual = backup()
            for _ in range(8):
                path = backup(automatic=True)
                os.utime(path, (time.time() - 90000, time.time() - 90000))
            automatic_backup()
            folder = Path(self.folder.name) / "backups" / "automatic"
            self.assertEqual(len(list(folder.glob("*.zip"))), 7)
            automatic_backup()
            self.assertEqual(len(list(folder.glob("*.zip"))), 7)
            self.assertTrue(manual.exists())
        # Startup and requests run the same backup path outside testing mode.
        with tempfile.TemporaryDirectory() as folder:
            app = create_app({"DATA_DIR": folder, "AUTO_BACKUP": True})
            copies = list((Path(folder) / "backups" / "automatic").glob("*.zip"))
            self.assertEqual(len(copies), 1)
            self.assertEqual(app.test_client().get("/setup").status_code, 200)
            self.assertEqual(len(list((Path(folder) / "backups" / "automatic").glob("*.zip"))), 1)
