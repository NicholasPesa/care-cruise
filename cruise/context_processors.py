"""Expose the configured business-rule thresholds to every template."""
from django.conf import settings


def care_settings(request):
    return {
        "FARE_MIN_AGE": settings.CARE_FARE_MIN_AGE,
        "BED_MIN_AGE": settings.CARE_BED_MIN_AGE,
        "MAX_PASSENGERS": settings.CARE_MAX_PASSENGERS_PER_BOOKING,
        "PUBLIC_DEMO": getattr(settings, "CARE_PUBLIC_DEMO", False),
    }
