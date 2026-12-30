from django import forms
from django.db import models
from django.urls import reverse
from wagtail.admin.forms import WagtailAdminModelForm
from wagtail.admin.panels import FieldPanel, HelpPanel
from wagtail.contrib.settings.models import BaseSiteSetting, register_setting
from wagtail.models import Page

from .fields import FieldMap
from .receiver import SetupError


class SettingsForm(WagtailAdminModelForm):
    secret = forms.CharField(
        label="Signing secret",
        required=False,
        max_length=255,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
        help_text="BirchSeek shows the secret one time, when you make the Webhook connector. A saved "
        "secret does not show here. Leave the field empty to keep it.",
    )

    def clean_secret(self) -> str:
        return self.cleaned_data["secret"].strip() or self.instance.secret

    def clean_parent(self) -> Page | None:
        parent = self.cleaned_data["parent"]
        if parent:
            try:
                model = FieldMap.from_settings().model
            except SetupError as error:
                raise forms.ValidationError(str(error)) from error
            if not model.can_create_at(parent.specific):
                raise forms.ValidationError(
                    f"A page of the type {model._meta.verbose_name} cannot be under this page."
                )
        return parent


@register_setting(icon="download")
class BirchSeekSettings(BaseSiteSetting):
    secret = models.CharField(max_length=255, blank=True)
    parent = models.ForeignKey(
        Page,
        verbose_name="Parent page",
        help_text="New articles go under this page.",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    publish = models.BooleanField(
        "Publish at once",
        default=False,
        help_text="For a new article only. When this is off, a new article is a draft. An update keeps the "
        "status that you set.",
    )

    base_form_class = SettingsForm
    select_related = ["parent"]
    panels = [
        HelpPanel(template="wagtail_birchseek/connect.html", heading="Connect this site"),
        FieldPanel("secret"),
        FieldPanel("parent"),
        FieldPanel("publish"),
        HelpPanel(template="wagtail_birchseek/last_delivery.html", heading="Last delivery"),
    ]

    class Meta:
        verbose_name = "BirchSeek"

    @property
    def endpoint(self) -> str:
        # BirchSeek posts over https only.
        root = self.site.root_url.replace("http://", "https://", 1)
        return root + reverse("wagtail_birchseek:deliver")

    @property
    def last_delivery(self) -> "Delivery | None":
        return self.site.birchseek_deliveries.first()


class ImportedArticle(models.Model):
    """The page of an article, and its structured data. A deleted page takes its row along."""

    article_id = models.UUIDField(unique=True)
    page = models.OneToOneField(Page, on_delete=models.CASCADE, related_name="+")
    schema = models.JSONField(default=dict)

    def __str__(self) -> str:
        return str(self.article_id)


class Delivery(models.Model):
    """The last deliveries: to answer a repeated one with the same result, and for the settings screen."""

    site = models.ForeignKey(
        "wagtailcore.Site", on_delete=models.CASCADE, related_name="birchseek_deliveries"
    )
    delivery_id = models.CharField(max_length=64)
    received_at = models.DateTimeField(auto_now=True)
    title = models.TextField()
    answer = models.JSONField(null=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-received_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "delivery_id"], name="birchseek_unique_delivery"
            )
        ]

    def __str__(self) -> str:
        return self.delivery_id
