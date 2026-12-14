"""Unlisted, publicly accessible report diagrams."""
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET


@require_GET
def index(request):
    response = render(request, "model_review.html")
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    return response


@require_GET
@xframe_options_sameorigin
def pdf(request, model):
    files = {"logical": "logical.pdf", "relational": "relational.pdf"}
    if model not in files:
        raise Http404
    file_path = Path(settings.BASE_DIR) / "model_documents" / files[model]
    try:
        document = file_path.open("rb")
    except FileNotFoundError:
        raise Http404("Model unavailable")
    response = FileResponse(document, content_type="application/pdf")
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    return response
