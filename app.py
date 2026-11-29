"""Entry point for hosts that detect Python applications at the repository root."""
import os

from studyspace.studyspace_app import create_app

os.environ.setdefault("STUDYSPACE_DATA", "/data")
os.environ.setdefault("HTTPS_ONLY", "1")
app = create_app()

if __name__ == "__main__":
    from waitress import serve

    serve(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
          max_request_body_size=app.config["MAX_CONTENT_LENGTH"])
