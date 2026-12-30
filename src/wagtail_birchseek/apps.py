from django.apps import AppConfig
from django.core.checks import register


class BirchSeekConfig(AppConfig):
    name = "wagtail_birchseek"
    verbose_name = "BirchSeek"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from .checks import check_setup

        register(check_setup)
