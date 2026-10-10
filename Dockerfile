FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MAPS_HEADLESS=true \
    FB_HEADLESS=true

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && rm -rf /root/.cache/pip

RUN playwright install --with-deps chromium \
    && rm -rf /root/.cache/ms-playwright/ffmpeg-*

COPY . .

RUN mkdir -p static/downloads cookies \
    && find /app -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null \
    && find /app -type f -name '*.pyc' -delete

EXPOSE 8000

CMD ["gunicorn", "--bind=0.0.0.0:8000", "--timeout", "1200", "--workers", "2", "app:app"]
