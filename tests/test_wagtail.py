import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from wagtail.embeds.models import Embed
from wagtail.images import get_image_model
from wagtail.models import Locale

from tests.base import SECRET, SiteTestCase, payload
from tests.site.models import BlogPage, IndexPage, MarkdownPage, OwnBlocksPage, RichTextPage
from wagtail_birchseek.checks import check_setup
from wagtail_birchseek.models import BirchSeekSettings, Delivery, ImportedArticle


def page_model(name, **fields):
    return override_settings(BIRCHSEEK={"PAGE_MODEL": f"site.{name}", "FIELDS": fields})


class ArticleTest(SiteTestCase):
    def test_a_new_article_is_a_draft_with_all_its_fields(self):
        answer = self.deliver(payload()).json()
        page = BlogPage.objects.get()
        self.assertEqual(
            answer,
            {
                "ok": True,
                "id": str(page.pk),
                "status": "draft",
                "url": "http://localhost/blog/how-to-choose-a-reporting-tool/",
            },
        )
        self.assertFalse(page.live)
        self.assertEqual(page.get_parent().pk, self.blog.pk)
        self.assertEqual(page.author, "Jane Editor")
        self.assertEqual(str(page.date), "2026-12-27")
        self.assertEqual({tag.name for tag in page.tags.all()}, {"reporting", "buying guides"})
        self.assertEqual(len(page.intro), 40)
        self.assertEqual(
            page.seo_title, "How to choose a reporting tool: a test you can do in a day"
        )
        self.assertTrue(page.search_description.startswith("Compare reporting tools"))
        self.assertEqual(
            page.hero_image.description, "A person checks a claim against its source page"
        )
        self.assertEqual(
            [block.block_type for block in page.body],
            ["text", "image", "table", "text", "video", "text"],
        )
        latest = page.get_latest_revision_as_object()
        self.assertEqual(latest.body.get_prep_value(), page.body.get_prep_value())
        self.assertEqual({tag.name for tag in latest.tags.all()}, {"reporting", "buying guides"})

    def test_the_ready_blocks_have_the_content(self):
        self.deliver(
            payload(
                html='<p>A <a href="https://example.com/?a=1&amp;b=2">b</a></p><table><thead><tr><th>T</th></tr></thead><tbody><tr><td><a href="https://example.com/">c</a></td></tr></tbody></table><p><img src="https://api.birchseek.com/m/x.webp" alt="Alt"></p>'
            )
        )
        text, table, image = BlogPage.objects.get().body
        self.assertEqual(
            text.value.source, '<p>A <a href="https://example.com/?a=1&amp;b=2">b</a></p>'
        )
        self.assertEqual(table.value.columns[0]["heading"], "T")
        self.assertIn(
            'href="https://example.com/"', str(table.value.row_data[0]["values"][0].source)
        )
        self.assertEqual((image.value.contextual_alt_text, image.value.decorative), ("Alt", False))

    def test_the_page_shows_each_part_and_the_head_tags(self):
        self.publish_at_once()
        answer = self.deliver(payload()).json()
        self.assertEqual(answer["status"], "published")
        html = self.client.get("/blog/how-to-choose-a-reporting-tool/").text
        for part in (
            "<h1>How to choose a reporting tool</h1>",
            "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
            "2 minutes",
            "<blockquote>",
            'alt="A draft on its way to a website"',
            '<link rel="canonical" href="http://localhost/blog/how-to-choose-a-reporting-tool/">',
            '<meta property="og:image" content="http://localhost/media/images/',
            '<script type="application/ld+json">{"@context": "https://schema.org"',
        ):
            self.assertIn(part, html)
        self.assertEqual(html.count("<h1"), 1)
        self.assertEqual(html.count('name="description"'), 1)
        self.assertNotIn("api.birchseek.com", html)
        self.assertNotIn("application/ld+json", self.client.get("/blog/").text)

    def test_structured_data_cannot_close_its_script(self):
        self.publish_at_once()
        self.deliver(payload(schema={"name": "</script><b>"}))
        self.assertIn(
            '{"name": "\\u003c/script>\\u003cb>"}',
            self.client.get("/blog/how-to-choose-a-reporting-tool/").text,
        )

    def test_scripts_and_other_frames_are_taken_out(self):
        self.deliver(
            payload(
                html='<p onclick="x()">A</p><script>alert(1)</script><iframe src="https://example.com/"></iframe><p><a href="javascript:x()">b</a></p>'
            )
        )
        source = str(BlogPage.objects.get().body.get_prep_value())
        for part in ("onclick", "alert", "iframe", "javascript"):
            self.assertNotIn(part, source)

    def test_a_failed_copy_keeps_the_address(self):
        url = "https://api.birchseek.com/m/missing.webp"
        with self.assertLogs("birchseek", "ERROR"):
            self.deliver(
                payload(html=f'<p>A</p><p><img src="{url}" alt="B"></p>', featured_image=None)
            )
        page = BlogPage.objects.get()
        self.assertIsNone(page.hero_image)
        self.assertIn(url, page.body.render_as_block())

    def test_an_image_is_copied_one_time(self):
        article = payload()
        self.deliver(article)
        names = [image.file.name for image in get_image_model().objects.all()]
        self.assertEqual(len(names), 2)
        for image in (article["article"]["featured_image"], *article["article"]["images"]):
            image["sha256"] = "0" * 64
        self.deliver(article)
        self.assertEqual(get_image_model().objects.count(), 2)

    def publish_at_once(self):
        BirchSeekSettings.objects.update(publish=True)


class UpdateTest(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.first = self.deliver(payload()).json()
        self.page = BlogPage.objects.get()

    def update(self):
        return self.deliver(
            payload(title="New", html="<p>New text</p>", tags=["other"], slug="other")
        ).json()

    def test_a_draft_stays_a_draft(self):
        self.assertEqual(self.update(), self.first)
        page = BlogPage.objects.get()
        self.assertFalse(page.live)
        latest = page.get_latest_revision_as_object()
        self.assertEqual((latest.title, latest.slug), ("New", self.page.slug))
        self.assertIn("New text", str(latest.body))
        self.assertEqual({tag.name for tag in latest.tags.all()}, {"reporting", "buying guides"})

    def test_a_live_page_shows_the_update_and_keeps_the_choices_of_a_person(self):
        self.page.slug, self.page.author = "mine", "Me"
        self.page.save_revision().publish()
        answer = self.update()
        self.assertEqual(
            (answer["status"], answer["url"]), ("published", "http://localhost/blog/mine/")
        )
        page = BlogPage.objects.get()
        self.assertEqual(
            (page.title, page.author, page.has_unpublished_changes), ("New", "Me", False)
        )

    def test_unpublished_changes_of_a_person_stay_unpublished(self):
        self.page.save_revision().publish()
        page = BlogPage.objects.get()
        page.author = "Draft author"
        page.save_revision()
        self.update()
        page = BlogPage.objects.get()
        self.assertEqual((page.title, page.author), ("New", "Jane Editor"))
        self.assertTrue(page.has_unpublished_changes)
        latest = page.get_latest_revision_as_object()
        self.assertEqual((latest.title, latest.author), ("New", "Draft author"))

    def test_a_deleted_page_comes_back(self):
        self.page.delete()
        self.assertEqual(ImportedArticle.objects.count(), 0)
        self.assertEqual(self.update()["status"], "draft")
        self.assertEqual(BlogPage.objects.count(), 1)

    def test_a_taken_slug_gets_a_number(self):
        answer = self.deliver(payload(id=str(uuid.uuid4()))).json()
        self.assertTrue(answer["url"].endswith("/how-to-choose-a-reporting-tool-2/"))

    def test_an_update_works_after_the_parent_page_changed(self):
        BirchSeekSettings.objects.update(parent=None)
        self.assertEqual(self.update()["ok"], True)


class DeliveryTest(SiteTestCase):
    def test_a_repeated_delivery_writes_nothing(self):
        first = self.deliver(payload(), delivery_id="a").json()
        BlogPage.objects.update(title="Mine")
        self.assertEqual(self.deliver(payload(), delivery_id="a").json(), first)
        self.assertEqual(BlogPage.objects.get().title, "Mine")

    def test_a_failure_is_shown_and_the_next_try_works(self):
        BirchSeekSettings.objects.update(parent=None)
        with self.assertLogs("birchseek", "ERROR"):
            response = self.deliver(payload(), delivery_id="a")
        self.assertEqual(
            (response.status_code, response.json()["error"]), (500, Delivery.objects.get().error)
        )
        BirchSeekSettings.objects.update(parent=self.blog)
        self.assertEqual(self.deliver(payload(), delivery_id="a").status_code, 200)
        self.assertEqual(Delivery.objects.get().error, "")

    def test_an_error_leaves_no_page_and_shows_no_detail(self):
        with (
            patch.object(ImportedArticle.objects, "create", side_effect=RuntimeError("password=1")),
            self.assertLogs("birchseek", "ERROR"),
        ):
            response = self.deliver(payload())
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("password", response.text)
        self.assertEqual(BlogPage.objects.count(), 0)

    def test_keeps_the_last_100(self):
        for number in range(101):
            Delivery.objects.create(
                site=self.site, delivery_id=str(number), title="T", answer={"id": "1"}
            )
        self.deliver(payload(), delivery_id="new")
        self.assertEqual(Delivery.objects.count(), 100)
        self.assertEqual(Delivery.objects.first().delivery_id, "new")

    def test_a_test_event_checks_the_setup_and_writes_nothing(self):
        data = {**payload(), "test": True}
        self.assertEqual(self.deliver(data).json(), {"ok": True, "test": True})
        self.assertEqual((BlogPage.objects.count(), Delivery.objects.count()), (0, 0))
        BirchSeekSettings.objects.update(parent=None)
        self.assertEqual(self.deliver(data).status_code, 500)

    def test_no_secret_refuses_each_request(self):
        BirchSeekSettings.objects.update(secret="")
        self.assertEqual(self.deliver({"event": "ping"}, secret="").status_code, 401)


class PageModelTest(SiteTestCase):
    @page_model("OwnBlocksPage")
    def test_own_blocks(self):
        self.deliver(payload())
        page = OwnBlocksPage.objects.get()
        self.assertEqual(
            [b.block_type for b in page.content], ["paragraph", "picture", "grid", "paragraph"]
        )
        self.assertEqual(
            page.content[2].value["data"][1], ["Import a file", "2 minutes", "5 minutes"]
        )
        self.assertIn('embedtype="media"', page.content[3].value.source)
        self.assertIn("youtube-nocookie", page.content.render_as_block())

    @page_model("RichTextPage")
    def test_rich_text(self):
        self.deliver(payload(excerpt="A < B"))
        page = RichTextPage.objects.get()
        self.assertEqual(page.intro, "<p>A &lt; B</p>")
        image = get_image_model().objects.get(description="A draft on its way to a website")
        self.assertIn(
            f'<embed alt="A draft on its way to a website" embedtype="image" format="fullwidth" id="{image.pk}"/>',
            page.body,
        )
        self.assertIn("<table>", page.body)
        self.assertEqual(Embed.objects.get().url, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    @page_model("MarkdownPage", date="published")
    def test_markdown(self):
        self.deliver(payload())
        page = MarkdownPage.objects.get()
        self.assertIn("| Task | Tool A | Tool B |", page.text)
        self.assertRegex(
            page.text,
            r"!\[A draft on its way to a website\]\(/media/original_images/\w{64,}\.png\)",
        )
        self.assertEqual(page.published.isoformat(), "2026-12-27T09:30:00+00:00")

    @override_settings(
        WAGTAIL_I18N_ENABLED=True, WAGTAIL_CONTENT_LANGUAGES=[("en", "English"), ("fr", "French")]
    )
    def test_an_article_goes_under_the_parent_in_its_language(self):
        french = self.blog.copy_for_translation(
            Locale.objects.create(language_code="fr"), copy_parents=True
        )
        self.deliver(payload(locale="fr-FR"))
        self.assertEqual(BlogPage.objects.get().get_parent().pk, french.pk)

    def test_checks_name_a_problem(self):
        self.assertEqual(check_setup(None), [])
        for options, expected in (
            ({}, "PAGE_MODEL"),
            ({"PAGE_MODEL": "auth.User"}, "PAGE_MODEL"),
            ({"PAGE_MODEL": "site.NoTextPage"}, "no field for the text"),
            ({"PAGE_MODEL": "site.BlogPage", "FIELDS": {"image": "intro"}}, "intro"),
            ({"PAGE_MODEL": "site.BlogPage", "FIELDS": {"nope": "intro"}}, "nope"),
        ):
            with self.subTest(expected), override_settings(BIRCHSEEK=options):
                self.assertIn(expected, check_setup(None)[0].msg)

    @page_model("BlogPage", excerpt=None, author=None)
    def test_a_field_can_be_off(self):
        self.deliver(payload())
        self.assertEqual((BlogPage.objects.get().intro, BlogPage.objects.get().author), ("", ""))


class SettingsScreenTest(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(
            get_user_model().objects.create_superuser("a", "a@example.com", "a")
        )
        self.url = reverse(
            "wagtailsettings:edit", args=["wagtail_birchseek", "birchseeksettings", self.site.pk]
        )

    def test_shows_the_endpoint_and_never_the_secret(self):
        html = self.client.get(self.url).text
        self.assertIn("https://localhost/birchseek/deliver/", html)
        self.assertIn("A secret is saved.", html)
        self.assertIn("No article received yet.", html)
        self.assertNotIn(SECRET, html)

    def test_shows_the_last_delivery(self):
        self.deliver(payload())
        self.assertIn("saved as a draft", self.client.get(self.url).text)
        BirchSeekSettings.objects.update(parent=None)
        with self.assertLogs("birchseek", "ERROR"):
            self.deliver(payload(id=str(uuid.uuid4())))
        self.assertIn("Select a parent page", self.client.get(self.url).text)

    def test_an_empty_secret_keeps_the_saved_one(self):
        self.client.post(self.url, {"secret": "", "parent": self.blog.pk, "publish": "on"})
        options = BirchSeekSettings.objects.get()
        self.assertEqual((options.secret, options.publish), (SECRET, True))
        self.client.post(self.url, {"secret": " whsec_new ", "parent": self.blog.pk})
        self.assertEqual(BirchSeekSettings.objects.get().secret, "whsec_new")

    def test_refuses_a_parent_that_cannot_have_articles(self):
        home = self.blog.get_parent()
        response = self.client.post(self.url, {"secret": "", "parent": home.pk})
        self.assertContains(response, "cannot be under this page")
        self.assertEqual(IndexPage.objects.get().pk, BirchSeekSettings.objects.get().parent_id)

    def test_the_editor_opens_the_page(self):
        page_id = self.deliver(payload()).json()["id"]
        response = self.client.get(reverse("wagtailadmin_pages:edit", args=[page_id]))
        self.assertEqual(response.status_code, 200)
