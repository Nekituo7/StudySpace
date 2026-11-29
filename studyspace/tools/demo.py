"""Disposable local preview. Never reads or modifies the real classroom data."""
import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studyspace_app import create_app
from studyspace_app.db import get_db
from werkzeug.security import generate_password_hash
from waitress import serve


def main():
    with tempfile.TemporaryDirectory(prefix="studyspace-demo-") as folder:
        app = create_app({"DATA_DIR": folder})
        with app.app_context():
            connection = get_db()
            hashed = generate_password_hash("StudySpace-demo-2026!")
            with connection:
                connection.executemany("INSERT INTO users(id,name,login,password,role) VALUES(?,?,?,?,?)", [
                    (1, "Александра", "teacher", hashed, "teacher"),
                    (2, "Анна Смирнова", "anna", hashed, "student"),
                    (3, "Михаил Петров", "mikhail", hashed, "student"),
                    (4, "София Ким", "sofia", hashed, "student"),
                    (5, "Артём Волков", "artem", hashed, "student"),
                ])
                today = date.today()
                connection.executemany("INSERT INTO lessons(student,day,time,title) VALUES(?,?,?,?)", [
                    (2, today.isoformat(), "16:00", "English: разговорная практика"),
                    (4, today.isoformat(), "18:30", "中文: знакомство и приветствия"),
                    (3, (today + timedelta(days=1)).isoformat(), "12:00", "Present Perfect в диалогах"),
                    (2, (today + timedelta(days=2)).isoformat(), "17:00", "Small talk & everyday English"),
                ])
                connection.executemany("INSERT INTO homework(id,student,title,body,due,attachment) VALUES(?,?,?,?,?,?)", [
                    (1, 2, "A little about me", "Напишите 5–7 предложений о себе на английском. Расскажите о своих увлечениях и планах.\n\nМожно записать голосовой ответ — потренируем произношение вместе!", (today + timedelta(days=2)).isoformat(), ""),
                    (2, 2, "Reading: A perfect weekend", "Прочитайте короткий рассказ на странице 24 и ответьте на вопросы 1–5. Обратите внимание на новые выражения.", (today + timedelta(days=4)).isoformat(), ""),
                    (3, 3, "Five new words", "Составьте пять предложений с новыми словами из урока.", (today + timedelta(days=1)).isoformat(), ""),
                ])
                connection.execute("INSERT INTO submissions(homework,student,body,attachment,audio,grade,feedback) VALUES(1,2,?,'','','5',?)",
                                   ("Hi! My name is Anna. I love reading and learning new languages.", "Отличное начало, Анна! Попробуй добавить пару предложений о своих планах."))
                connection.execute("INSERT INTO submissions(homework,student,body,attachment,audio) VALUES(3,3,?,'','')", ("My five sentences are ready!",))
                questions = [{"q": "Как сказать «знакомиться» по-английски?", "opts": ["To meet", "To read", "To write", "To sleep"], "correct": 0},
                             {"q": "Choose the correct sentence", "opts": ["She have a book", "She has a book", "She having a book", "She haves a book"], "correct": 1}]
                connection.execute("INSERT INTO tests(id,student,title,questions) VALUES(1,2,?,?)", ("Everyday English · слова и фразы", json.dumps(questions, ensure_ascii=False)))
                connection.execute("INSERT INTO results(test,student,score,total,answers) VALUES(1,2,1,2,'[\"0\",\"0\"]')")
        print("Disposable demo: http://127.0.0.1:8001", flush=True)
        print("Demo login: teacher or anna; password: StudySpace-demo-2026!", flush=True)
        serve(app, host="127.0.0.1", port=8001, threads=4)


if __name__ == "__main__":
    main()
