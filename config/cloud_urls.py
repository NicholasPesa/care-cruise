from django.db import connection
from django.http import HttpResponse
from django.urls import path
from .urls import urlpatterns as app_urls


def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM NTN_APP_LOCK LIMIT 1")
        ready = cursor.fetchone() is not None
    return HttpResponse("ready" if ready else "starting", status=200 if ready else 503, content_type="text/plain")


urlpatterns = [path("healthz/", health), *app_urls]
