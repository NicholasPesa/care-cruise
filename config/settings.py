import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY or SECRET_KEY == "replace-with-a-generated-secret":
    raise ImproperlyConfigured("Run scripts/setup_native.py to configure the private .env first.")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "accounts", "cruise",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware", "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "templates"],
              "APP_DIRS": True, "OPTIONS": {"context_processors": [
                  "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
                  "django.contrib.messages.context_processors.messages",
                  "cruise.context_processors.care_settings"]}}]
WSGI_APPLICATION = "config.wsgi.application"
DB_NAME = os.environ.get("DB_NAME", "NTN_CARE_PART2")
if DB_NAME != "NTN_CARE_PART2":
    raise ImproperlyConfigured("This starter uses only NTN_CARE_PART2. Do not point it at the Part I database.")
DATABASES = {"default": {
    "ENGINE": "django.db.backends.mysql", "NAME": DB_NAME,
    "USER": os.environ.get("DB_USER", "care_part2"), "PASSWORD": os.environ.get("DB_PASSWORD", ""),
    "HOST": os.environ.get("DB_HOST", "127.0.0.1"), "PORT": os.environ.get("DB_PORT", "3306"),
    "OPTIONS": {"charset": "utf8mb4", "isolation_level": "read committed",
                "init_command": "SET sql_mode='STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION', innodb_lock_wait_timeout=8"},
    "TEST": {"NAME": "test_NTN_CARE_PART2", "CHARSET": "utf8mb4"},
}}
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
# The submitted cruise model has naive local timestamps. Keep this explicit
# for the first catalog slice; finalize time-zone policy before booking work.
USE_TZ = False
# Business-rule settings. See README.md.
# PROVISIONAL ASSUMPTION: the business case says prices are charged "per passenger over the age
# of 5" but also "children under 5 stay free"; the age-five fare is ambiguous. The website charges
# from CARE_FARE_MIN_AGE (default 5, matching bed usage) until the team/TA confirms otherwise.
CARE_FARE_MIN_AGE = int(os.environ.get("CARE_FARE_MIN_AGE", "5"))
CARE_BED_MIN_AGE = 5          # stateroom footnote: beds include guests aged 5 and up
CARE_MAX_PASSENGERS_PER_BOOKING = 12
CARE_PAYMENT_METHODS = ["Credit card", "Debit card", "Bank transfer", "Cash"]
CARE_GROUP_TYPES = ["Individual", "Family", "Friends", "Other"]
CARE_PACKAGE_BASES = ["PER_NIGHT", "PER_TRIP"]
CARE_DEADLOCK_ATTEMPTS = 3

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "home"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
