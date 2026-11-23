# Deployment

The deployment configuration runs Django with Gunicorn in a container. WhiteNoise serves the compiled frontend assets. MySQL runs as a separate service; the application container does not store database records.

## Configuration

The repository includes `.env.vercel.example` with placeholders. For local cloud-management commands, copy it to the ignored `.env.vercel` file and supply values for a dedicated database:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt
cp .env.vercel.example .env.vercel
python3 -c 'import secrets; print(secrets.token_urlsafe(64))'
```

Use the generated value as `DJANGO_SECRET_KEY`. Keep it stable across deployments. On Windows, the virtual environment's Python executable is `.venv\Scripts\python.exe`.

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Private Django signing key |
| `MYSQL_HOST` | Database hostname |
| `MYSQL_PORT` | Database service port |
| `MYSQL_DATABASE` | Dedicated application database name |
| `MYSQL_USER` | Database account |
| `MYSQL_PASSWORD` | Database password |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated application hostnames, without a scheme or path |

Set the same values in the hosting project's environment configuration. Private environment files are excluded from Git and the Docker build context. Do not paste actual values into documentation, source files, or issue reports.

For Aiven MySQL, download the service's public CA certificate and save it as `certs/mysql-ca.pem`. Replace the certificate if deploying against a different service. `config/vercel.py` uses it to verify the database certificate and hostname. The CA certificate is public; private keys must not be committed.

If `mysqlclient` cannot build on macOS, install `mysql-client` and `pkg-config`, then set the library search path before repeating the dependency installation:

```sh
brew install mysql-client pkg-config
export PKG_CONFIG_PATH="$(brew --prefix mysql-client)/lib/pkgconfig"
```

## Initialize the database

These commands target the database in `.env.vercel`. Confirm the target before running migrations or seeding data.

```sh
.venv/bin/python scripts/manage_vercel.py check
.venv/bin/python scripts/manage_vercel.py migrate --noinput
.venv/bin/python scripts/manage_vercel.py seed_cloud_catalog
.venv/bin/python scripts/manage_vercel.py baseline_check
.venv/bin/python scripts/manage_vercel.py createsuperuser
```

`seed_cloud_catalog` fills an empty catalog with synthetic sailings and staff-visible example bookings. It does not create the local demo accounts. Create the administrator through the interactive command; visitors register their own accounts. Do not put administrator credentials in Git.

Migrations are an explicit management step, rather than part of container startup. Apply reviewed migrations before deploying code that requires them. Inspect a failed migration before retrying because MySQL DDL can commit partway through a migration.

## Deploy the container

Configure the hosting project to use this repository's root and the environment variables above. The Vercel configuration is in `vercel.json` and `Dockerfile.vercel`.

During the build, the container compiles frontend assets, installs Python dependencies, and runs `collectstatic`. At runtime, `scripts/serve_vercel.sh` starts Gunicorn using the provided `PORT`. Production settings disable debug pages, require HTTPS, and use secure session and CSRF cookies.

`config/vercel.py` also accepts hostnames from `VERCEL_URL` and `VERCEL_PROJECT_PRODUCTION_URL` when they are supplied by the host. Explicitly configure `DJANGO_ALLOWED_HOSTS` if those variables are unavailable. Give preview deployments a separate database if previews are enabled.

## Verify and troubleshoot

Check `/healthz/` for `ready`, then open `/trips/` and verify the stylesheet and future departures. Register a fictional customer, create a booking, and record a simulated payment. With an authorized staff account, verify bookings, the payment ledger, and reports.

| Symptom | Check |
| --- | --- |
| HTTP 400 or CSRF 403 | Application hostname, `DJANGO_ALLOWED_HOSTS`, and HTTPS configuration |
| HTTP 500 | Runtime traceback, required environment variables, database connectivity, migrations, and CA certificate |
| Missing styles or scripts | Frontend build output and static-file collection |
| Database connection failure | Service readiness, hostname, port, credentials, TLS certificate, and network access |

An environment change must be included in a new deployment to affect running application instances. Run automated tests against the isolated local database described in [LOCAL_SETUP.md](../LOCAL_SETUP.md), rather than against the shared cloud database.
