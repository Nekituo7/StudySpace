"""Private uploads: allowlisted extensions, signatures and random storage names."""
import secrets
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from flask import abort, current_app, g, request

DOCUMENTS = {".pdf", ".doc", ".docx"}
ATTACHMENTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"} | DOCUMENTS
AUDIO = {".wav", ".mp3", ".ogg", ".webm", ".m4a", ".mp4", ".aac"}
MAX_FILES = 3
MIMES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".gif": "image/gif", ".webp": "image/webp", ".pdf": "application/pdf",
         ".doc": "application/msword",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         ".wav": "audio/wav", ".mp3": "audio/mpeg", ".ogg": "audio/ogg",
         ".webm": "audio/webm", ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac"}


def signature_matches(ext, head):
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {".jpg", ".jpeg"}:
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".gif":
        return head.startswith((b"GIF87a", b"GIF89a"))
    if ext in {".webp", ".wav"}:
        return head[:4] == b"RIFF" and head[8:12] == (b"WEBP" if ext == ".webp" else b"WAVE")
    if ext == ".pdf":
        return head.startswith(b"%PDF-")
    if ext == ".doc":
        return head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    if ext == ".ogg":
        return head.startswith(b"OggS")
    if ext == ".webm":
        return head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in head
    if ext in {".m4a", ".mp4"}:
        return head[4:8] == b"ftyp" and head[8:12] in {b"M4A ", b"M4B ", b"isom", b"iso2", b"mp41", b"mp42", b"dash"}
    if ext == ".mp3":
        return head.startswith(b"ID3") or len(head) >= 2 and head[0] == 255 and head[1] & 0xE6 == 0xE2
    if ext == ".aac":
        return len(head) >= 2 and head[0] == 255 and head[1] & 0xF6 == 0xF0
    return False


def word_archive_matches(stream):
    try:
        with ZipFile(stream) as archive:
            return all(not archive.getinfo(name).is_dir() for name in (
                "[Content_Types].xml", "_rels/.rels", "word/document.xml",
            ))
    except (BadZipFile, KeyError, UnicodeDecodeError):
        return False


def attachment_keys(value):
    # Older rows contain one storage key. Multiple keys use the same format separated by spaces.
    return (value or "").split()


def attachment_items(value):
    from .db import query

    keys = attachment_keys(value)
    if not keys:
        return []
    placeholders = ",".join("?" for _ in keys)
    originals = {row["name"]: row["original"] for row in query(
        f"SELECT name,original FROM attachment_names WHERE name IN ({placeholders})", keys,
    )}
    return [(key, originals.get(key) or f"Файл {index}{Path(key).suffix}")
            for index, key in enumerate(keys, 1)]


def uploaded_files(field, limit):
    files = [file for file in request.files.getlist(field) if file.filename]
    if len(files) > limit:
        abort(400, "Можно прикрепить до трёх файлов, включая одну голосовую запись.")
    return files


def save_attachments(connection, files):
    keys = []
    for file in files:
        key = save(file, ATTACHMENTS)
        original = file.filename.replace("\\", "/").rsplit("/", 1)[-1]
        original = "".join(char for char in original if char.isprintable())[:240]
        connection.execute("INSERT INTO attachment_names(name,original) VALUES(?,?)", (key, original))
        keys.append(key)
    return keys


def save(uploaded, allowed):
    uploaded.stream.seek(0, 2)
    g.upload_bytes = g.get("upload_bytes", 0) + uploaded.stream.tell()
    if g.upload_bytes > current_app.config["MAX_UPLOAD_BYTES"]:
        abort(413)
    uploaded.stream.seek(0)
    ext = Path(uploaded.filename).suffix.lower()
    if ext not in allowed:
        description = "аудиофайл" if allowed == AUDIO else "изображение, PDF или документ Word (.doc, .docx)"
        abort(400, f"Этот формат файла не поддерживается. Выберите {description}.")
    matches = (word_archive_matches(uploaded.stream) if ext == ".docx"
               else signature_matches(ext, uploaded.stream.read(4096)))
    if not matches:
        abort(400, "Содержимое файла не соответствует его формату.")
    uploaded.stream.seek(0)
    name = secrets.token_hex(24) + ext
    target = current_app.config["DATA_DIR"] / "uploads" / name
    g.saved_uploads.append(target)
    with target.open("xb") as file:
        while chunk := uploaded.stream.read(64 * 1024):
            file.write(chunk)
    target.chmod(0o600)
    return name
