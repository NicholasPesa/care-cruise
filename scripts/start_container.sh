#!/bin/sh
set -eu
# Each container launch gets a fresh signing key. Store it for management
# commands executed inside this container as well as the server process.
umask 077
python -c 'import secrets; from pathlib import Path; Path(".env").write_text("DJANGO_SECRET_KEY=" + secrets.token_urlsafe(50) + "\n")'
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py baseline_check
python manage.py check
exec python manage.py runserver 0.0.0.0:8000 --noreload
