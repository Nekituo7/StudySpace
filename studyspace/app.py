"""StudySpace entry point. Run locally with Python 3.11+."""
import argparse
import os

from studyspace_app import create_app

app = create_app()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="StudySpace")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8000"))
    parser.add_argument("--backup", action="store_true")
    args = parser.parse_args()
    if args.backup:
        from studyspace_app.db import backup
        with app.app_context():
            print(backup())
    else:
        from waitress import serve
        print(f"StudySpace: http://{args.host}:{args.port}", flush=True)
        serve(app, host=args.host, port=args.port, threads=4,
              max_request_body_size=app.config["MAX_CONTENT_LENGTH"])
