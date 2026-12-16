#!/bin/sh
set -eu
python manage.py migrate --noinput
exec gunicorn config.wsgi:application --bind unix:/run/ekopen-demo/web.sock \
    --worker-tmp-dir /tmp --workers 2 --threads 4 --timeout 60
