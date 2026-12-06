#!/bin/sh
set -eu

echo "[backend] Applying database migrations..."
python manage.py migrate --noinput

echo "[backend] Ensuring initial superuser exists (if configured)..."
python scripts/create_superuser.py

PORT_VALUE="${PORT:-8000}"
echo "[backend] Starting Gunicorn on 0.0.0.0:${PORT_VALUE}..."
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT_VALUE}" \
  --workers "${GUNICORN_WORKERS:-2}" \
  --threads "${GUNICORN_THREADS:-4}" \
  --timeout "${GUNICORN_TIMEOUT:-120}" \
  --access-logfile - \
  --error-logfile -
