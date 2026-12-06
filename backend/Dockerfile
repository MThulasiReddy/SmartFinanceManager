FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

RUN sed -i 's/\r$//' /app/entrypoint.sh /app/scripts/create_superuser.py \
    && chmod +x /app/entrypoint.sh /app/scripts/create_superuser.py \
    && mkdir -p /app/media /app/staticfiles \
    && DJANGO_DEBUG=False DJANGO_SECRET_KEY=build-only-secret-key python manage.py collectstatic --noinput

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health/')" || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
