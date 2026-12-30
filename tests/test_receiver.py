import time
import uuid
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.error import HTTPError

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import path

from tests.base import SECRET, SiteTestCase, payload, sign
from wagtail_birchseek.receiver import (
    Article,
    ImageError,
    InvalidPayload,
    ReceiverView,
    Stored,
    download_image,
    is_birchseek_image,
    verify_signature,
)

VALID = {
    "id": str(uuid.uuid4()),
    "title": " Title ",
    "slug": "t",
    "html": "<p>A</p>",
    "markdown": "A",
}


class SignatureTest(SimpleTestCase):
    NOW = 1_800_000_000
    BODY = b'{"event":"ping"}'

    def check(self, header, body=BODY, secret=SECRET):
        return verify_signature(body, header, secret, now=self.NOW)

    def test_headers(self):
        good = sign(self.BODY, at=self.NOW)
        self.assertTrue(self.check(good))
        self.assertTrue(self.check(good.replace(",v1=", ",v1=00,v1=")))
        self.assertTrue(self.check(sign(self.BODY, at=self.NOW - 300)))
        for name, header in {
            "old": sign(self.BODY, at=self.NOW - 301),
            "future": sign(self.BODY, at=self.NOW + 301),
            "other time": good.replace(str(self.NOW), str(self.NOW - 1)),
            "other version": good.replace("v1=", "v0="),
            "no time": good.split(",")[1],
            "no value": "t,v1",
            "not ASCII": "t=１８０００００００,v1=é",
            "empty": "",
        }.items():
            with self.subTest(name):
                self.assertFalse(self.check(header))

    def test_another_body_or_no_secret(self):
        self.assertFalse(self.check(sign(self.BODY, at=self.NOW), body=self.BODY + b" "))
        self.assertFalse(self.check(sign(self.BODY, secret="", at=self.NOW), secret=""))


class ArticleTest(SimpleTestCase):
    def test_reads_the_fields(self):
        article = Article.from_payload(payload()["article"])
        self.assertTrue(article.html.startswith("<p>A team"))
        self.assertTrue(article.markdown.startswith("A team"))
        self.assertEqual(article.published_at, datetime(2026, 12, 27, 9, 30, tzinfo=timezone.utc))
        self.assertEqual(article.featured_image.width, 1376)
        self.assertEqual(article.video.id, "dQw4w9WgXcQ")
        self.assertEqual(article.faq[0].answer, "Two weeks shows most of the weekly tasks.")
        self.assertEqual(article.citations[0].source_title, "IANA")

    def test_missing_fields_are_empty(self):
        article = Article.from_payload(
            {
                **VALID,
                "tags": ["a", " a ", "", 3, "b"],
                "images": ["x", {"alt": "no address"}],
                "published_at": "no",
            }
        )
        self.assertEqual((article.title, article.seo_title), ("Title", "Title"))
        self.assertEqual((article.tags, article.images, article.schema), (["a", "b"], [], {}))
        self.assertAlmostEqual(article.published_at.timestamp(), time.time(), delta=5)

    def test_gives_a_quote_only_when_it_is_on_the_source_page(self):
        rows = [
            {"source_quote": "Q", "verification_method": method}
            for method in ("substring", "model")
        ]
        article = Article.from_payload({**VALID, "citations": rows})
        self.assertEqual([citation.quote for citation in article.citations], ["Q", ""])

    def test_takes_out_an_opening_h1_that_repeats_the_title(self):
        for title, field, body, expected in (
            ("Tom & Jerry's", "html", "<h1>Tom &amp; jerry's</h1>\n<p>A</p>", "<p>A</p>"),
            ("Title", "html", "<h1>Other</h1><p>A</p>", "<h1>Other</h1><p>A</p>"),
            ("Title", "html", "<p>A</p><h1>Title</h1>", "<p>A</p><h1>Title</h1>"),
            ("Learn C#", "markdown", "# learn C# ##\n\nA", "A"),
            ("Use <b> & co", "markdown", "# Use &lt;b> & co\n\nA", "A"),
            ("Title", "markdown", "## Title\n\nA", "## Title\n\nA"),
        ):
            with self.subTest(body):
                article = Article.from_payload({**VALID, "title": title, field: body})
                self.assertEqual(getattr(article, field), expected)

    def test_refuses_a_bad_article(self):
        for data in (None, {**VALID, "id": "1"}, {**VALID, "title": " "}, {**VALID, "html": []}):
            with self.subTest(data), self.assertRaises(InvalidPayload):
                Article.from_payload(data)


class ImageTest(SimpleTestCase):
    def test_allows_the_birchseek_host_only(self):
        self.assertTrue(is_birchseek_image("https://api.birchseek.com/m/a.webp"))
        for url in (
            "http://api.birchseek.com/m/a.webp",
            "https://api.birchseek.com:8443/a.webp",
            "https://user@api.birchseek.com/a.webp",
            "https://api.birchseek.com@example.com/a.webp",
            "https://api.birchseek.com.example.com/a.webp",
            "https://169.254.169.254/",
            "file:///etc/passwd",
            "https://[",
            "",
        ):
            with self.subTest(url):
                self.assertFalse(is_birchseek_image(url))
                with self.assertRaises(ImageError):
                    download_image(url)

    def test_download(self):
        with self.answer("image/webp", b"file"):
            self.assertEqual(download_image("https://api.birchseek.com/a").extension, "webp")
        for mime, content in (
            ("image/svg+xml", b"<svg/>"),
            ("image/png", b"x" * (10 * 1024 * 1024 + 1)),
        ):
            with self.subTest(mime), self.answer(mime, content), self.assertRaises(ImageError):
                download_image("https://api.birchseek.com/a")

    def test_a_redirect_is_an_error(self):
        error = HTTPError("https://api.birchseek.com/a", 302, "Found", {}, None)
        with (
            patch("wagtail_birchseek.receiver.images._opener.open", side_effect=error),
            self.assertRaises(ImageError),
        ):
            download_image("https://api.birchseek.com/a")

    def answer(self, mime, content):
        import io
        from email.message import Message

        response = io.BytesIO(content)
        response.status = 200
        response.headers = Message()
        response.headers["Content-Type"] = mime
        return patch("wagtail_birchseek.receiver.images._opener.open", return_value=response)


class PlainView(ReceiverView):
    saved = []

    def get_secret(self):
        return SECRET

    def save_article(self, article):
        if article.slug == "broken":
            raise RuntimeError("password=1")
        self.saved.append(article)
        return Stored(id=len(self.saved), published=True, url="https://example.com/a")


urlpatterns = [path("plain/", PlainView.as_view())]


@override_settings(ROOT_URLCONF="tests.test_receiver")
class PlainDjangoTest(SiteTestCase):
    def setUp(self):
        cache.clear()
        PlainView.saved.clear()

    def send(self, data, **kwargs):
        return self.deliver(data, url="/plain/", **kwargs)

    def test_answers(self):
        self.assertEqual(self.client.get("/plain/").status_code, 405)
        self.assertEqual(self.send({"event": "ping"}, secret="wrong").status_code, 401)
        self.assertEqual(self.send(b"{no").status_code, 400)
        self.assertEqual(self.send(b"[]").status_code, 400)
        self.assertEqual(self.send({"event": "other"}).status_code, 400)
        self.assertEqual(self.send({"event": "article.published", "article": 1}).status_code, 400)
        self.assertEqual(self.send({"event": "ping"}).json()["ok"], True)
        self.assertEqual(self.send({**payload(), "test": True}).json(), {"ok": True, "test": True})
        self.assertEqual(PlainView.saved, [])

    def test_a_repeated_delivery_is_saved_one_time(self):
        first = self.send(payload(), delivery_id="a").json()
        self.assertEqual(
            first, {"ok": True, "id": "1", "status": "published", "url": "https://example.com/a"}
        )
        self.assertEqual(self.send(payload(), delivery_id="a").json(), first)
        self.assertEqual(len(PlainView.saved), 1)

    def test_an_error_shows_no_detail(self):
        with self.assertLogs("birchseek", "ERROR"):
            response = self.send(payload(slug="broken"))
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("password", response.text)
