"""Provision only the new Part II schema; prompt privately for DB administration.

Run with the starter venv, after the existing MySQL server has been started.
Does not read, alter, or import NTN_FINAL or any other original schema.
"""
import getpass
import os
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "NTN_CARE_PART2"
APP_USER = "care_part2"

def migrate(admin_user, admin_password):
    env = os.environ.copy()
    env.update(DB_NAME=DATABASE, DB_HOST="127.0.0.1", DB_PORT="3306",
               DB_USER=admin_user, DB_PASSWORD=admin_password)
    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, "manage.py", "makemigrations", "--check", "--dry-run"], cwd=ROOT, env=env, check=True)

def main():
    import MySQLdb
    from dotenv import dotenv_values
    env_path = ROOT / ".env"
    existing = dotenv_values(env_path) if env_path.exists() else None
    if existing and existing.get("DB_NAME") != DATABASE:
        raise SystemExit("Refusing to use an .env for another database.")
    print("Setup targets only the separate NTN_CARE_PART2 database.")
    admin_user = input("MySQL administrator username [root]: ").strip() or "root"
    admin_password = getpass.getpass("MySQL administrator password (not saved): ")
    db = MySQLdb.connect(host="127.0.0.1", port=3306, user=admin_user, passwd=admin_password, charset="utf8mb4")
    try:
        with db.cursor() as cursor:
            if existing:
                cursor.execute("SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME=%s", [DATABASE])
                if not cursor.fetchone():
                    raise SystemExit("The saved .env exists but its database is absent. Review it before continuing.")
                print("Using existing Part II configuration; applying pending migrations.")
                for host in ("localhost", "127.0.0.1"):
                    cursor.execute("GRANT ALL PRIVILEGES ON `test_NTN_CARE_PART2`.* TO %s@%s", [APP_USER, host])
            else:
                cursor.execute("SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME=%s", [DATABASE])
                if cursor.fetchone():
                    raise SystemExit("NTN_CARE_PART2 already exists without this project's .env. Nothing was changed.")
                cursor.execute("SELECT 1 FROM mysql.user WHERE User=%s AND Host IN ('localhost','127.0.0.1')", [APP_USER])
                if cursor.fetchone():
                    raise SystemExit("A care_part2 account already exists. Nothing was changed; review its configuration.")
                password = secrets.token_urlsafe(32)
                cursor.execute("CREATE DATABASE `NTN_CARE_PART2` CHARACTER SET utf8mb4")
                for host in ("localhost", "127.0.0.1"):
                    cursor.execute("CREATE USER %s@%s IDENTIFIED BY %s", [APP_USER, host, password])
                    cursor.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON `NTN_CARE_PART2`.* TO %s@%s", [APP_USER, host])
                    # The Django test runner creates and drops only this disposable test schema.
                    cursor.execute("GRANT ALL PRIVILEGES ON `test_NTN_CARE_PART2`.* TO %s@%s", [APP_USER, host])
                content = (f"DJANGO_SECRET_KEY={secrets.token_urlsafe(50)}\nDJANGO_DEBUG=1\n"
                           f"DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1\nDB_NAME={DATABASE}\n"
                           f"DB_USER={APP_USER}\nDB_PASSWORD={password}\nDB_HOST=127.0.0.1\nDB_PORT=3306\n")
                fd = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as file:
                    file.write(content)
                print("Created private application configuration and a limited local database user.")
        db.commit()
    finally:
        db.close()
    migrate(admin_user, admin_password)
    print("Database setup complete. Administrator credentials were not saved.")

if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Setup stopped. No existing project data is deleted.")
    except Exception as exc:
        # Driver exceptions can include user/host identifiers, but not passwords.
        print(f"Setup did not finish ({type(exc).__name__}). Check the MySQL server and administrator login.")
        print("Do not reset the database. Re-run setup to apply any pending migrations after fixing the cause.")
        raise SystemExit(1)
