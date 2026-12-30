from django.db import models
from modelcluster.contrib.taggit import ClusterTaggableManager
from modelcluster.fields import ParentalKey
from taggit.models import TaggedItemBase
from wagtail.admin.panels import FieldPanel
from wagtail.blocks import CharBlock, RichTextBlock
from wagtail.contrib.table_block.blocks import TableBlock
from wagtail.fields import RichTextField, StreamField
from wagtail.images.blocks import ImageChooserBlock
from wagtail.models import Page

from wagtail_birchseek.blocks import ArticleBody


class IndexPage(Page):
    template = "page.html"


class BlogPageTag(TaggedItemBase):
    content_object = ParentalKey("BlogPage", on_delete=models.CASCADE, related_name="tagged_items")


class BlogPage(Page):
    """Has a field for each part of an article, and the ready body."""

    template = "page.html"
    parent_page_types = ["site.IndexPage"]

    intro = models.CharField(max_length=40, blank=True)
    author = models.CharField(max_length=80, blank=True)
    date = models.DateField(null=True, blank=True)
    hero_image = models.ForeignKey(
        "wagtailimages.Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    tags = ClusterTaggableManager(through=BlogPageTag, blank=True)
    body = StreamField(ArticleBody())

    content_panels = [
        *Page.content_panels,
        *map(FieldPanel, ("intro", "author", "date", "hero_image", "tags", "body")),
    ]


class OwnBlocksPage(Page):
    """A StreamField from before the package, with fewer blocks."""

    template = "page.html"
    content = StreamField(
        [
            ("heading", CharBlock()),
            ("paragraph", RichTextBlock()),
            ("picture", ImageChooserBlock()),
            ("grid", TableBlock()),
        ]
    )
    content_panels = [*Page.content_panels, FieldPanel("content")]


class RichTextPage(Page):
    template = "page.html"
    intro = RichTextField(blank=True)
    body = RichTextField()
    content_panels = [*Page.content_panels, FieldPanel("intro"), FieldPanel("body")]


class MarkdownPage(Page):
    template = "page.html"
    text = models.TextField()
    published = models.DateTimeField(null=True, blank=True)
    content_panels = [*Page.content_panels, FieldPanel("text"), FieldPanel("published")]


class NoTextPage(Page):
    template = "page.html"
