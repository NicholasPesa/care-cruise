# Architecture and workflows

Website actions follow the same path: a Django template submits to a route in `config/urls.py`; the view checks authentication and validates the form; services enforce business rules; the database transaction reads or writes the relevant tables; the view renders the result or redirects to the updated page.

## Find the logic for a website action

| Website action | Main implementation | Data involved |
| --- | --- | --- |
| Register, log in, or log out | `accounts/views.py`, `accounts/forms.py`, `accounts/models.py` | User accounts, password hashes, and Django sessions |
| Apply for employee access or review an application | `accounts/views.py`, `accounts/models.py` | Employee application status and user roles |
| Browse trips and open a departure | `cruise/views.py`, `cruise/repository.py` | Trips, ports, itinerary, rooms, rates, and packages |
| Create a booking | `cruise/views.py`, `cruise/forms.py`, `cruise/services.py` | Group, room reservations, passengers, and request records |
| Edit or delete a booking, passenger, or room | `cruise/views.py`, `cruise/services.py` | Existing booking and its dependent records |
| Add or remove a package | `cruise/views.py`, `cruise/services.py` | Passenger eligibility, package prices, and purchased packages |
| Record a simulated payment | `cruise/views.py`, `cruise/services.py` | Bill, balance, payment ledger, and request records |
| Maintain catalog records | `cruise/staff_views.py`, `cruise/catalog.py`, `cruise/services.py` | Selected catalog table and referenced records |
| View staff bookings or payments | `cruise/staff_views.py`, `cruise/repository.py` | Booking records and payment ledger |
| Run a SQL report | `cruise/staff_views.py`, `cruise/reports.py`, `sql/analyses/` | Joins and aggregates over current cruise records |

Templates live under `templates/accounts/`, `templates/cruise/`, and `templates/staff/`. The form's action URL identifies its route. Match the route to its view in `config/urls.py`, then follow the service or repository calls in that view. `cruise/api.py` provides JSON endpoints that reuse the application's access and service rules.

## Account and employee access

Customer registration validates the form, stores a password hash, and creates a signed-in session. Login verifies credentials through Django authentication. A customer can read or change only their own bookings.

Employee registration creates an account and a pending application. It does not grant staff access immediately. An administrator reviews the application through Approvals. Approval grants staff access; rejection leaves customer access. Staff can maintain the catalog and inspect booking and payment records.

## Booking creation and changes

Booking creation checks the departure, room availability, passenger assignments, and room capacity. The service locks the relevant database records before reserving rooms. The group, reserved rooms, and passengers commit together; an error rolls the transaction back.

| Table | Role |
| --- | --- |
| `NTN_GROUP` | Booking and owner |
| `NTN_GROUP_STATEROOM` | Reserved rooms and captured room rates |
| `NTN_PASSENGER` | Travelers and room assignments |
| `NTN_PASSENGER_PACKAGE` | Purchased packages and captured prices |
| `NTN_PAYMENT` | Simulated payment ledger |
| `NTN_REQUEST_LOG` | Request records used to handle repeated submissions |

Always identify a booking using both `TRIP_ID` and `GROUP_NUMBER`. A unique trip/room constraint prevents two bookings from reserving the same room on the same sailing. Repeated booking and payment submissions use a request ID to return an earlier result rather than creating a duplicate.

Before payment, permitted edits can change rooms, passengers, and packages, subject to validation. After the first payment, fare-changing edits are locked. Name and contact corrections remain available. Unpaid bookings can be deleted with their dependent records.

## Packages, bills, and payments

Package purchases check passenger eligibility and prevent duplicate selections. Purchased package records and reserved rooms retain the prices used for the booking. The bill calculates charges from those captured prices and subtracts ledger payments.

Payment submission checks access, locks the booking records, recalculates the balance, and rejects non-positive amounts or amounts above the balance. A successful transaction saves the payment and request record, then displays the remaining balance. No external payment processor is called and no real card is charged.

The default fare setting counts passengers from age five, matching bed usage. The course wording for the age-five fare is ambiguous; `CARE_FARE_MIN_AGE` makes this assumption explicit and configurable. Cruise timestamps use local time with `USE_TZ=False`.

## Staff tools and reports

Staff catalog pages validate submitted fields and related records before changing the database. Booking and payment pages display current records. The six report pages run predefined SQL and show the query, its business purpose, and results. Query definitions are in `cruise/reports.py` and `sql/analyses/`.

## Data visibility and tests

Browser activity is saved in the database configured for that application instance. Local Docker installations use a separate local `NTN_CARE_PART2` schema. A deployed instance uses the external database named in its private environment configuration. Git does not synchronize database contents.

Customers see their own records under My bookings. Staff see broader records through staff pages. Direct database inspection requires a separately authorized MySQL connection; Git repository access alone does not provide one.

The local automated suite creates `test_NTN_CARE_PART2`, prints results in the terminal, and removes the test database afterward. It checks business rules, permissions, rollback, duplicate submissions, and concurrency. Setup and commands are in [LOCAL_SETUP.md](../LOCAL_SETUP.md).
