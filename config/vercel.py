"""Production settings for Vercel and a separate MySQL service."""
from .settings import *  # noqa: F403

DEBUG = False
# Send Django's unhandled request exceptions to the container logs. Django's
# default production configuration otherwise emails admins instead of printing
# the traceback, leaving only the 500 status in Vercel's request logs.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
    },
}
CARE_PUBLIC_DEMO = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
for variable in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
    hostname = os.environ.get(variable)
    if hostname and hostname not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(hostname)
CSRF_TRUSTED_ORIGINS = [f"https://{host}" for host in ALLOWED_HOSTS]

DATABASES["default"].update({
    "NAME": os.environ["MYSQL_DATABASE"],
    "HOST": os.environ["MYSQL_HOST"],
    "PORT": os.environ["MYSQL_PORT"],
    "USER": os.environ["MYSQL_USER"],
    "PASSWORD": os.environ["MYSQL_PASSWORD"],
    "CONN_MAX_AGE": 0,
})
DATABASES["default"]["OPTIONS"].update({
    "connect_timeout": 10,
    "read_timeout": 30,
    "write_timeout": 30,
    "ssl": {"ca": str(BASE_DIR / "certs" / "mysql-ca.pem")},
    "ssl_mode": "VERIFY_IDENTITY",
})

STATIC_URL = "/static/"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
ROOT_URLCONF = "config.cloud_urls"
