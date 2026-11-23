# CARE Cruise

CARE is a cruise booking application for Principles of Database Systems, Part II. Customers browse sailings, reserve staterooms, manage passengers, select packages, and record simulated payments. Staff maintain the cruise catalog, review bookings and payments, and run six SQL reports.

## Live demo

Open the deployed application: **[CARE Cruise](https://care-cruise-ashy.vercel.app)**.

Browse sailings and package options, or register a customer account to create and manage bookings. Employee registration requires administrator approval before staff tools become available. Payments are simulated, and submitted demo records are stored in the shared application database. Use fictional details when trying the workflows.

## Run locally

With Docker and Docker Compose installed, run this command from the repository root:

```sh
docker compose up --build
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The local setup creates an isolated MySQL database and synthetic demo accounts. See [LOCAL_SETUP.md](LOCAL_SETUP.md) for accounts, setup options, and verification commands.

## Documentation

| Guide | Contents |
| --- | --- |
| [Local setup](LOCAL_SETUP.md) | Start the application, use local demo accounts, build assets, and run tests. |
| [Architecture and workflows](docs/WORKFLOWS.md) | Follow website actions through routes, validation, services, and database tables. |
| [Deployment](docs/DEPLOYMENT.md) | Configure environment variables, initialize a cloud MySQL database, and deploy the application. |
| [Database certificate](certs/README.md) | Configure the public CA certificate used to verify the cloud database connection. |

## Technology

| Layer | Implementation |
| --- | --- |
| Backend | Python 3.12 and Django |
| Browser interface | Django templates, Tailwind CSS, React components, and shadcn/ui |
| Asset build | Vite and npm |
| Database | MySQL 8.4 locally; external MySQL for deployment |
| Deployment | Container configuration for Vercel, Gunicorn, and WhiteNoise |

Django renders the pages and processes form submissions. React enhances navigation and confirmation dialogs. The server validates access and business rules, then uses parameterized SQL for cruise records. Django manages users, password hashes, and sessions.

## Repository structure

| Path | Purpose |
| --- | --- |
| `accounts/` | Registration, login, user roles, and employee approvals |
| `config/` | Settings, routes, and deployment configuration |
| `cruise/` | Views, forms, booking services, SQL access, staff tools, and tests |
| `templates/` | Server-rendered pages and forms |
| `frontend/` | Styles, React components, and Vite configuration |
| `sql/` | Original business schema, Part II extensions, and report queries |
| `scripts/` | Local setup, asset builds, container startup, and cloud management |
| `certs/` | Public database CA certificate |

## Data and access

The database includes the original 18 NTN business tables, Part II extensions, and Django account/session tables. A booking is identified by the combination of `TRIP_ID` and `GROUP_NUMBER`.

Customers can access their own bookings. Approved employees can use staff pages. Administrators review employee applications. Git repository access does not grant application, database, or hosting access.

Local Docker data stays in a local volume. A deployed instance uses the database configured in its environment. Live database credentials, administrator accounts, personal records, database dumps, and private environment files do not belong in this repository. The example environment file contains placeholders; the documented demo accounts and Compose password are for isolated local use only.

## Validation

With the local containers running:

```sh
docker compose exec web python manage.py baseline_check
docker compose exec web python manage.py test -v 1
```

The suite covers ownership, roles, validation, rollback, duplicate submissions, CSRF, room availability races, concurrent payments, and deadlock retry. It creates a separate local test database and removes it after the run.

Payments are demonstration ledger entries. The application does not process real card charges.
