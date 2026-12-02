# CARE Cruise · Part II

This guide runs CARE with an isolated local MySQL database. See [README.md](README.md) for the project overview, [docs/WORKFLOWS.md](docs/WORKFLOWS.md) for the application logic, and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for cloud configuration.

## Start the website

**Prerequisite:** Install and open Docker Desktop with Docker Compose on Mac or Windows, or use Docker Engine with the Compose plugin on Linux. The first build needs internet access to download the images and Python dependencies.

1. Open a terminal in the repository root containing `compose.yaml`. If using a ZIP, extract it first. On Windows, PowerShell works.
2. Run the following command. Leave this terminal open during the demo.

   ```sh
   docker compose up --build
   ```

3. When the web log says **Starting development server**, open [http://127.0.0.1:8000](http://127.0.0.1:8000). Select **Trips**. A fresh setup includes synthetic sailings with upcoming departures relative to the seed date.

Compose starts MySQL 8.4, waits for it to accept queries, and starts Django. Django applies the schema migrations, creates the demo accounts, populates an empty catalog, and checks the 18 original tables. Each computer stores its own reservations in a local Docker volume. This path does not require a separate Python or MySQL installation.

**Stop and resume.** Press Ctrl+C to stop. In the same folder, run `docker compose up` to resume. To remove the containers while keeping the database, run `docker compose down`. The `-v` option deletes your local demo database. You may need to sign in again after restarting.

**Troubleshooting.** If Docker reports it cannot connect to its daemon, open Docker Desktop and wait for the engine to start. If port 8000 is busy, change the mapping in `compose.yaml` to `"127.0.0.1:8001:8000"`, run `docker compose up` again, and open [http://127.0.0.1:8001](http://127.0.0.1:8001). To inspect a startup failure, run `docker compose logs --tail=60 db web` from the extracted folder.

## Sign in and try the workflows

These are public, synthetic local demo credentials. The Compose database password is also a local fixture, not a cloud credential. Do not use these values for deployed accounts or a shared database. The public deployment's `seed_cloud_catalog` command does not create these accounts.

| Role          | Email                  | Password         | Where to start                                      |
| ------------- | ---------------------- | ---------------- | --------------------------------------------------- |
| Customer 1    | customer1@example.com  | Demo-Customer-1! | Trips → choose an upcoming sailing → Book this trip |
| Customer 2    | customer2@example.com  | Demo-Customer-2! | My bookings, in a private browser window            |
| Employee      | staff@care.example.com | Demo-Staff-2026! | Staff → Bookings or Payment ledger                  |
| Administrator | admin@care.example.com | Demo-Admin-2026! | Approvals to review employee requests               |

1. **Browse.** Open Trips, search by port or country, then open an upcoming departure. Its detail page shows itinerary stops, room availability, rates, dining, and activities. Rooms & packages lists room types and package prices.
2. **Book.** Sign in as Customer 1, choose an available room, and assign at least one passenger to it. Submit the form. The booking detail page shows the trip and group numbers, passengers, and itemized bill. You can return through My bookings.
3. **Edit and pay.** Add an eligible package to a passenger. Record a small simulated payment and check the remaining balance. After the first payment, fare-changing edits are locked. Name and contact corrections remain available. Customer 2 can access only their own bookings.
4. **Operate the cruise.** Sign in as the employee to search bookings, maintain trips, ports, rooms, rates, dining and activities, or review payments.
5. **Approve staff.** While signed out, use the employee registration form to create a new applicant. The applicant starts with customer access. Sign in as the administrator, open Approvals, and approve or reject the request. On approval, the applicant gains access to Staff.

## Architecture

| Layer                       | Files                                                                   | Responsibility                                                                                                                                                    |
| --------------------------- | ----------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Browser pages               | `templates/`, `frontend/`, `static/dist/`                               | Django renders HTML forms and tables. The browser displays the pages and posts entries back to Django.                                                            |
| Routing and accounts        | `config/urls.py`, `accounts/`                                           | URLs select a view. Django manages email login, password hashes, sessions, roles, and employee applications.                                                      |
| Cruise workflows            | `cruise/views.py`, `forms.py`, `services.py` inside `cruise/`           | Views validate submissions and call services. Services check ownership, availability, capacity, age eligibility, prices, and the unpaid balance.                  |
| Data access and staff tools | `cruise/repository.py`, `catalog.py`, `staff_views.py` inside `cruise/` | Parameterized SQL reads and writes the cruise tables. Staff pages manage catalog records.                                                                         |
| Database                    | `sql/`, `accounts/migrations/`, `cruise/migrations/`                    | MySQL stores the original 18 NTN business tables, Part II extensions, and Django account/session tables in `NTN_CARE_PART2`.                                      |
| JSON access                 | `cruise/api.py`                                                         | `/api/v1/trips/` lists sailings. Signed-in customers can open `/api/v1/my-bookings/`. Protected endpoints reuse the same access and payment rules as the website. |

**Follow one booking into the database.** When a customer submits **Book this trip**, Django checks the trip and rooms under database locks. It writes the booking owner and group to `NTN_GROUP`, the reserved rooms and their rates to `NTN_GROUP_STATEROOM`, and each traveler to `NTN_PASSENGER`. The group is identified by **both** `GROUP_NUMBER` and `TRIP_ID`, so group 1 on one trip is distinct from group 1 on another. These writes commit together. If any write fails, the transaction rolls back.

A unique constraint on trip and room prevents two groups from taking the same room on the same sailing. A request ID lets a repeated booking or payment submission return its earlier result. Simulated payments append to `NTN_PAYMENT`. The bill uses the captured room and package rates, then subtracts recorded payments to calculate the balance. The demo counts beds and charges room fares from age five by default. The exact age-five fare remains a provisional course assumption.

## Verify your installation

With Compose running, use a second terminal in the same folder.

```sh
docker compose exec web python manage.py baseline_check
docker compose exec web python manage.py test -v 1
```

The first command checks baseline columns and primary keys and prints row counts. The suite uses a separate MySQL database named `test_NTN_CARE_PART2`. It covers access rules, bookings, bills, duplicate submissions, rollback, a last-room race, concurrent payments, and deadlock retry.

## Alternative for an existing native macOS MySQL setup

Use this path if you already run Python 3.12 and MySQL 8.4 locally. Start the MySQL service, ensure the MySQL client development files and compiler are available, then run the following from the extracted folder.

```sh
sh scripts/start_native.sh
```

The script creates a virtual environment, installs the Python dependencies, and prompts for a local MySQL administrator on first setup. It generates a private application configuration, applies migrations, loads the demo data, and starts Django. The native installer requires an available `NTN_CARE_PART2` schema name and `care_part2` account name for a fresh setup. If an existing CARE installation already owns them, use the isolated Docker setup for this copy. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) when the server starts.

## Building the redesigned frontend

The timetable design lives in Django templates and `frontend/`. The frontend uses Vite, React, Tailwind and shadcn/ui for confirmation dialogs. Fonts are bundled locally. With Node.js 20 or newer installed, run `sh scripts/build_assets.sh` after changing `frontend/` or `templates/`. The native start script builds missing or outdated assets, and both Dockerfiles compile them in a Node stage. The deployment image collects hashed CSS, JavaScript and fonts for WhiteNoise during the build.
