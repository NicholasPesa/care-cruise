# CARE on Vercel with GitHub collaboration

Follow these steps in order. This copy contains the application and Vercel configuration. Vercel runs Django in a container with Gunicorn and WhiteNoise. A dedicated Aiven MySQL service stores the data. The schema, bookings and SQL reports use the existing MySQL implementation. The container runtime is currently in beta on Vercel.

## 1. Use this folder

The prepared folder on Ninad's Mac is:

```sh
cd "/Users/ninadrade/Desktop/nyu course/Principles of database systems/output/CARE_Vercel"
```

From a downloaded ZIP, extract it and open the CARE_Vercel folder instead. It must contain manage.py, Dockerfile.vercel, vercel.json, accounts and cruise. Open a new Terminal tab for commands. The active code in this copy came from the clean team ZIP previously created for sharing. Compare any more recent local edits before making this the team's working copy. Use LOCAL_SETUP.md to run a separate local database.

## 2. Create the cloud MySQL service

Open https://console.aiven.io and create a project. Choose Services → Create service → MySQL. Pick the plan and region you want and review any charges before creation. Choose a region near the Vercel function region. Use a dedicated service for this demo. Wait for Running.

From its Overview / Connection information, collect host, port, database name, username and password. Aiven normally creates defaultdb. Download the service's CA certificate and put it in this project's certs folder as **mysql-ca.pem**. The configuration verifies the database's certificate and hostname using that file. The CA certificate is public and goes into Git with the app. Keep the database password in the environment configuration.

Aiven reference: https://aiven.io/docs/products/mysql/get-started
Certificate reference: https://aiven.io/docs/products/mysql/howto/connect-from-mysql-workbench

## 3. Configure and initialize the cloud database

From this CARE_Vercel folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt
cp .env.vercel.example .env.vercel
python3 -c 'import secrets; print(secrets.token_urlsafe(64))'
```

Use the generated value for DJANGO_SECRET_KEY in .env.vercel. Fill the five MYSQL values with the Aiven details. Save the file. Keep DJANGO_ALLOWED_HOSTS as a placeholder until you have the Vercel production hostname. The script below loads .env.vercel and uses config.vercel.

```sh
.venv/bin/python scripts/manage_vercel.py check
.venv/bin/python scripts/manage_vercel.py migrate --noinput
.venv/bin/python scripts/manage_vercel.py seed_cloud_catalog
.venv/bin/python scripts/manage_vercel.py baseline_check
.venv/bin/python scripts/manage_vercel.py createsuperuser
```

Enter a private administrator email and password when asked. Sample trips and ownerless example bookings are loaded for staff to show in the demo. Visitors register their own customer accounts. The local demo administrator is disabled in the public configuration. Payments are simulated ledger entries.

If pip cannot build mysqlclient on a Mac that lacks the client libraries, install them with `brew install mysql-client pkg-config`. Run `export PKG_CONFIG_PATH="$(brew --prefix mysql-client)/lib/pkgconfig"` in that Terminal tab and repeat the pip command. A database connection error should be resolved using the Aiven host, port, service readiness, CA file and access settings before continuing.

Migrations are run explicitly during setup. For a later schema change, review the migration and run the migrate command against the matching cloud database before deploying code that needs it. MySQL DDL can commit partway, so inspect a failed migration before retrying.

## 4. Create the GitHub repository

Sign into GitHub, open https://github.com/new, and create a repository under your personal account named **care-cruise**. Choose **Private**. Leave the options to add a README, .gitignore and license unchecked because the folder already has its files. Click Create repository.

Initialize a repository inside this exact project folder:

```sh
git init -b main
git rev-parse --show-toplevel
```

The second command must print the CARE_Vercel directory. The containing NYU workspace inherits a home-directory Git repository, which is why this project needs its own repository.

Now stage and review the app:

```sh
git add .
git diff --cached --name-only
git status --short
```

The staged paths should contain this app, its public CA certificate and the example environment file. The real .env.vercel and .venv folder are ignored. Commit and push, replacing YOUR_GITHUB_USERNAME with your actual username:

```sh
git commit -m "Add CARE Django and MySQL application"
gh auth login
gh auth setup-git
git remote add origin https://github.com/YOUR_GITHUB_USERNAME/care-cruise.git
git push -u origin main
```

The GitHub CLI is already installed on Ninad's Mac. During login choose GitHub.com, HTTPS and browser sign-in. If Git asks for an author identity, set your actual name and GitHub-verified email with `git config user.name "YOUR NAME"` and `git config user.email "YOUR VERIFIED EMAIL"`, then repeat the commit. These commands set the identity for this repository.

GitHub reference: https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-new-repository

## 5. Invite Nick and Tiffany

Ask each teammate for their exact GitHub username. In care-cruise open Settings → Collaborators → Add people. Search the username, select the matching account and send the invitation. Repeat for the other teammate. Each must accept. A collaborator in a personal repository can read the private source, clone it, push branches and open pull requests.

GitHub reference: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository

## 6. Import the repository into Vercel

Sign into https://vercel.com with the GitHub account that owns care-cruise. Choose Add New → Project. Authorize Vercel to access care-cruise and import it. Name the project as you prefer. Keep the repository root as the root directory. Dockerfile.vercel and the container framework in vercel.json select the container deployment. Leave build command, output directory and install command at the detected defaults.

Before clicking Deploy, enter the following as environment variables for **Production**, using your values from .env.vercel:

| Variable | Value |
|---|---|
| DJANGO_SECRET_KEY | Your generated fixed signing key |
| MYSQL_HOST | Aiven service hostname |
| MYSQL_PORT | Aiven service port |
| MYSQL_DATABASE | defaultdb or your dedicated schema name |
| MYSQL_USER | Aiven database username |
| MYSQL_PASSWORD | Aiven database password |

The container sets DJANGO_SETTINGS_MODULE=config.vercel, compiles the redesigned frontend with npm, installs the native MySQL client libraries, and collects hashed static files while building. Vercel supplies the listening PORT. Django reads the generated Vercel URL through its system environment variables. If automatic exposure of system environment variables is disabled in your Vercel project, enable it or set DJANGO_ALLOWED_HOSTS explicitly to the production hostname.

Click Deploy and read the build and runtime logs. Wait for Ready. Keep Preview deployments attached to a separate demo database if you configure them later.

Container reference: https://vercel.com/kb/guide/docker
Environment reference: https://vercel.com/docs/environment-variables

## 7. Verify the shared URL

Open the production domain shown in Vercel in a private browser window. Append /healthz/ and check for ready. Open /trips/ and verify future sailings and styles. Register a customer with fictional details, book a room, view My bookings and record a simulated payment. Sign in as the administrator you created and open the staff pages and reports. Share the production base URL with the group. Access continues while Vercel and MySQL are available, even when your laptop is off.

If visitors see Vercel authentication, check the project's Deployment Protection settings for the production environment. Choose access appropriate for the class demo.

For a 400 or CSRF 403, copy the exact production hostname, without https:// or a slash, into DJANGO_ALLOWED_HOSTS in Vercel and redeploy. A changed environment variable applies to the next deployment. If the app returns 500, inspect runtime logs first and verify the database connection details and committed CA certificate.

## 8. Work together

Each teammate clones the repo and creates a branch, for example:

```sh
git clone https://github.com/YOUR_GITHUB_USERNAME/care-cruise.git
cd care-cruise
git switch -c feature/trip-page
```

After their edit, they review the changes, add the relevant files, commit and push the branch. They open a pull request into main. Review it together and merge it. Follow LOCAL_SETUP.md for their local Django/MySQL setup. The real environment file is absent from the repository, so each teammate creates their own local configuration. Code changes synchronize through Git. The cloud database holds shared demo data independently.

GitHub access and Vercel deployment access are separate. GitHub Free supports private repository collaborators. Vercel's Hobby plan has restrictions for authoring deployments from private repositories, and its docs describe different treatment for personal and organization repositories. If it blocks a teammate's deployment, keep that teammate's work in GitHub and publish a deployment authored by the Vercel owner, or use a Pro team with the contributors added. Confirm the current rule in the actual deployment message. Use your personal GitHub account for the repository in this guide.

Collaboration reference: https://vercel.com/docs/git
Troubleshooting reference: https://vercel.com/docs/deployments/troubleshoot-project-collaboration

## Verification of this prepared copy

The added Python configuration, routes, static collection, shell syntax and ignored-secret rules were checked locally. The container image, Aiven TLS connection and Vercel deployment require the external services and credentials you create above. The existing 28-test evidence applies to the original MySQL application. Run those tests using a disposable local test database when you change application behavior.
