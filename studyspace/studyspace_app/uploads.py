"""Private uploads: allowlisted extensions, signatures and random storage names."""
import secrets
from pathlib import Path

from flask import abort, current_app, g, request

IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"}
AUDIO = {".wav", ".mp3", ".ogg", ".webm", ".m4a", ".mp4", ".aac"}
MIMES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".gif": "image/gif", ".webp": "image/webp", ".pdf": "application/pdf",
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


def save(field, allowed):
    uploaded = request.files.get(field)
    if not uploaded or not uploaded.filename:
        return ""
    uploaded.stream.seek(0, 2)
    g.upload_bytes = g.get("upload_bytes", 0) + uploaded.stream.tell()
    if g.upload_bytes > current_app.config["MAX_UPLOAD_BYTES"]:
        abort(413)
    uploaded.stream.seek(0)
    ext = Path(uploaded.filename).suffix.lower()
    if ext not in allowed:
        abort(400, "Этот формат файла не поддерживается. Выберите изображение, PDF или аудио.")
    if not signature_matches(ext, uploaded.stream.read(4096)):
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
