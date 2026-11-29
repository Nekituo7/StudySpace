FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STUDYSPACE_DATA=/data \
    HTTPS_ONLY=1 \
    TZ=Europe/Moscow \
    PORT=8000

COPY studyspace/requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY studyspace/app.py .
COPY studyspace/studyspace_app ./studyspace_app

EXPOSE 8000
CMD ["python", "app.py", "--host", "0.0.0.0"]
