import os

from django.contrib.auth import get_user_model
from django.core.management import BaseCommand, call_command
from wagtail.models import Page, Site

from tests.site.models import IndexPage
from wagtail_birchseek.models import BirchSeekSettings


class Command(BaseCommand):
    help = "Makes the test site, with the secret of $BIRCHSEEK_SECRET and the user admin / admin"

    def add_arguments(self, parser):
        parser.add_argument("--publish", action="store_true")

    def handle(self, *args, publish, **options):
        call_command("migrate", verbosity=0)
        site = Site.objects.get()
        blog = IndexPage.objects.first()
        if blog is None:
            blog = Page.objects.get(depth=2).add_child(
                instance=IndexPage(title="Blog", slug="blog")
            )
            get_user_model().objects.create_superuser("admin", "admin@example.com", "admin")
        BirchSeekSettings.objects.update_or_create(
            site=site,
            defaults={
                "secret": os.environ.get("BIRCHSEEK_SECRET", "whsec_test"),
                "parent": blog,
                "publish": publish,
            },
        )
