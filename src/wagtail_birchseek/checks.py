from django.apps import apps
from django.core.checks import Error
from django.urls import NoReverseMatch, reverse

from .fields import FieldMap
from .receiver import SetupError


def check_setup(app_configs, **kwargs):
    errors = []
    if not apps.is_installed("wagtail.contrib.settings"):
        errors.append(
            Error(
                'BirchSeek needs "wagtail.contrib.settings" in INSTALLED_APPS.',
                id="birchseek.E001",
            )
        )
    try:
        FieldMap.from_settings()
    except SetupError as error:
        errors.append(Error(str(error), id="birchseek.E002"))
    try:
        reverse("wagtail_birchseek:deliver")
    except NoReverseMatch:
        errors.append(
            Error(
                'Add path("birchseek/", include("wagtail_birchseek.urls")) to your URLs, before wagtail_urls.',
                id="birchseek.E003",
            )
        )
    return errors
