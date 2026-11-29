"""Server-side form validation. Browser validation is only a convenience."""
import re
from datetime import date, time
from urllib.parse import urlsplit

from flask import abort, request


def text(field, maximum=200, required=True):
    value = request.form.get(field, "").strip()
    if (required and not value) or len(value) > maximum or "\x00" in value:
        abort(400, "Заполните обязательные поля и соблюдайте ограничения длины.")
    return value


def valid_password(value):
    return 6 <= len(value) <= 128 and bool(re.search(r"[A-Za-z]", value)) and bool(re.search(r"[0-9]", value))


def account_identity():
    name = text("name", 80)
    login = text("login", 64)
    if not re.fullmatch(r"[A-Za-z0-9_.@+-]{3,64}", login):
        abort(400, "Логин: от 3 до 64 латинских букв, цифры и символы _.@+-.")
    return name, login


def credentials():
    name, login = account_identity()
    password = request.form.get("password", "")
    if not valid_password(password):
        abort(400, "Пароль должен содержать от 6 до 128 символов, включая английские буквы и цифры.")
    return name, login, password


def day(field, required=True):
    value = text(field, 10, required)
    if not value:
        return ""
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
    except ValueError:
        abort(400, "Укажите корректную дату.")
    return value


def meeting_url():
    value = text("meeting_url", 2048, required=False)
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or "\\" in value
                or any(ord(char) <= 32 or ord(char) == 127 for char in value)):
            raise ValueError
        parsed.port
    except ValueError:
        abort(400, "Введите полную ссылку на конференцию, начиная с https:// или http://.")
    return value


def lesson_time():
    value = text("time", 5)
    try:
        if time.fromisoformat(value).strftime("%H:%M") != value:
            raise ValueError
    except ValueError:
        abort(400, "Укажите время в формате ЧЧ:ММ.")
    return value


def questions():
    result = []
    for i in range(1, 21):
        question = text(f"q{i}", 1000, required=False)
        if not question:
            continue
        options = [text(f"o{i}_{j}", 500) for j in range(4)]
        correct = request.form.get(f"c{i}", "")
        if len(set(options)) != 4 or correct not in {"0", "1", "2", "3"}:
            abort(400, "Укажите четыре разных варианта и один правильный ответ.")
        result.append({"q": question, "opts": options, "correct": int(correct)})
    if not result:
        abort(400, "Добавьте хотя бы один вопрос.")
    return result


def grade_color(value, total=None):
    """Classify five-point grades, percentages and score/total results."""
    try:
        raw = str(value).strip().replace(",", ".")
        if total is not None:
            score, maximum = float(value), float(total)
        elif raw.endswith("%"):
            score, maximum = float(raw[:-1]), 100
        elif "/" in raw:
            score, maximum = map(float, raw.split("/"))
        else:
            score = float(raw)
            maximum = 5 if score <= 5 else 100
        if maximum <= 0 or not 0 <= score <= maximum:
            return "grade-neutral"
        percent = score / maximum * 100
        return "grade-" + ("excellent" if percent >= 90 else "good" if percent >= 70 else "fair" if percent >= 50 else "low")
    except (ValueError, TypeError, OverflowError):
        return "grade-neutral"
