import hashlib
import hmac
import io
import json
import time
import uuid
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings
from PIL import Image as PillowImage
from wagtail.models import Page, Site

from tests.site.models import IndexPage
from wagtail_birchseek.models import BirchSeekSettings
from wagtail_birchseek.receiver import ImageError, ImageFile

SECRET = "whsec_test"
PAYLOAD = (Path(__file__).parent / "article.json").read_text()


def payload(**article):
    data = json.loads(PAYLOAD)
    data["article"].update(article)
    return data


def sign(body: bytes, secret=SECRET, at=None):
    at = int(time.time()) if at is None else at
    digest = hmac.new(secret.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={at},v1={digest}"


def png(url):
    """A different file for each address, as `download_image` gives it."""
    if "missing" in url:
        raise ImageError("The download failed.")
    buffer = io.BytesIO()
    color = tuple(hashlib.sha256(url.encode()).digest()[:3])
    PillowImage.new("RGB", (8, 4), color).save(buffer, "PNG")
    content = buffer.getvalue()
    return ImageFile(content, hashlib.sha256(content).hexdigest(), "png")


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)
class SiteTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.site = Site.objects.get()
        cls.blog = Page.objects.get(depth=2).add_child(
            instance=IndexPage(title="Blog", slug="blog")
        )
        cls.options = BirchSeekSettings.objects.create(
            site=cls.site, secret=SECRET, parent=cls.blog
        )

    def setUp(self):
        self.downloads = patch("wagtail_birchseek.library.download_image", side_effect=png).start()
        self.addCleanup(patch.stopall)

    def deliver(self, data, delivery_id=None, url="/birchseek/deliver/", **signature):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        return self.client.post(
            url,
            body,
            content_type="application/json",
            headers={
                "X-BirchSeek-Signature": sign(body, **signature),
                "X-BirchSeek-Delivery-Id": delivery_id or str(uuid.uuid4()),
            },
        )
