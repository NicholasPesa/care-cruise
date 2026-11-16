#!/bin/sh
set -eu
PROJECT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$PROJECT_DIR"
if ! python3 -c 'import socket; socket.create_connection(("127.0.0.1",3306),timeout=2).close()' 2>/dev/null; then
  printf '%s\n' 'MySQL is installed but is not running on localhost:3306.' 'Start it in the MySQL settings panel, or run this yourself in Terminal:' 'sudo /usr/local/mysql/support-files/mysql.server start' 'Then run ./scripts/start_native.sh again.'
  exit 1
fi
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import django, MySQLdb, dotenv' 2>/dev/null; then
  if [ -x /usr/local/mysql/bin/mysql_config ]; then
    export MYSQLCLIENT_CFLAGS="-I/usr/local/mysql/include"
    export MYSQLCLIENT_LDFLAGS="-L/usr/local/mysql/lib -lmysqlclient -Wl,-rpath,/usr/local/mysql/lib"
  fi
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.lock.txt
fi
if [ ! -f .env ]; then
  .venv/bin/python scripts/setup_native.py
fi
if [ ! -f static/dist/app.css ] || [ -n "$(find frontend/src templates -newer static/dist/app.css -type f 2>/dev/null | head -1)" ]; then
  sh scripts/build_assets.sh
fi
.venv/bin/python manage.py check
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py baseline_check
printf '%s\n' 'Open http://127.0.0.1:8000 . Press Control-C to stop the website.'
exec .venv/bin/python manage.py runserver 127.0.0.1:8000
