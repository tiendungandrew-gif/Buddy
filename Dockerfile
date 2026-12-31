# ---- Stage 1: Build ----
FROM python:3.11-slim AS builder

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ---- Stage 2: Production ----
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer \
    tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Vào site-packages hệ thống: user non-root đọc được (pip --user thì không).
COPY --from=builder /install /usr/local

# Security: run as non-root user
RUN useradd -m appuser

# Giữ đúng layout của repo để `--app-dir src` và alembic chạy y như ở local.
COPY src/backend /app/src/backend
COPY db /app/db
COPY alembic.ini /app/
RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn backend.main:app --app-dir src --host 0.0.0.0 --port 8000"]
