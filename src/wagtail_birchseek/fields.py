from dataclasses import dataclass

from django.apps import apps
from django.conf import settings
from django.db.models import CharField, DateField, Field, ForeignKey, TextField
from taggit.managers import TaggableManager
from wagtail.blocks import RichTextBlock
from wagtail.fields import StreamField
from wagtail.images import get_image_model
from wagtail.models import Page

from .receiver import SetupError

NAMES = {
    "body": ("body", "content", "text"),
    "excerpt": ("intro", "introduction", "excerpt", "summary", "teaser", "subtitle"),
    "image": (
        "hero_image",
        "header_image",
        "featured_image",
        "feed_image",
        "main_image",
        "cover_image",
        "image",
    ),
    "tags": ("tags",),
    "date": ("date", "publish_date", "published_date", "date_published", "post_date"),
    "author": ("author", "author_name"),
}


@dataclass(frozen=True, slots=True)
class FieldMap:
    """The page model for articles, and the name of its field for each part of an article."""

    model: type[Page]
    body: str
    excerpt: str | None
    image: str | None
    tags: str | None
    date: str | None
    author: str | None

    @classmethod
    def from_settings(cls) -> "FieldMap":
        options = getattr(settings, "BIRCHSEEK", {})
        model = _page_model(options.get("PAGE_MODEL", ""))
        chosen = options.get("FIELDS", {})
        if unknown := set(chosen) - set(NAMES):
            raise SetupError(
                f'BIRCHSEEK["FIELDS"] has unknown keys: {", ".join(sorted(unknown))}. '
                f"The keys are {', '.join(NAMES)}."
            )
        fields = {
            part: _chosen(model, part, chosen[part]) if part in chosen else _found(model, part)
            for part in NAMES
        }
        if fields["body"] is None:
            raise SetupError(
                f'{model.__name__} has no field for the text. Set BIRCHSEEK["FIELDS"]["body"] to a '
                "StreamField with a rich text block, a RichTextField or a TextField."
            )
        return cls(model=model, **fields)


def _page_model(name: str) -> type[Page]:
    try:
        model = apps.get_model(name)
    except (LookupError, ValueError):
        model = None
    if model is None or not issubclass(model, Page):
        raise SetupError(
            'Set BIRCHSEEK["PAGE_MODEL"] to the page model for articles, for example "blog.BlogPage".'
        )
    return model


def _found(model: type[Page], part: str) -> str | None:
    fields = {field.name: field for field in model._meta.get_fields()}
    return next(
        (name for name in NAMES[part] if _fits(part, fields.get(name))),
        None,
    )


def _chosen(model: type[Page], part: str, name: str | None) -> str | None:
    if not name:
        return None
    fields = {field.name: field for field in model._meta.get_fields()}
    if not _fits(part, fields.get(name)):
        raise SetupError(
            f'BIRCHSEEK["FIELDS"]["{part}"]: {model.__name__} has no field "{name}" of a type that fits.'
        )
    return name


def _fits(part: str, field: Field | None) -> bool:
    if part == "body":
        if isinstance(field, StreamField):
            blocks = field.stream_block.child_blocks.values()
            return any(isinstance(block, RichTextBlock) for block in blocks)
        return isinstance(field, TextField)
    if part == "image":
        return isinstance(field, ForeignKey) and field.related_model is get_image_model()
    if part == "tags":
        return isinstance(field, TaggableManager)
    if part == "date":
        return isinstance(field, DateField)
    return isinstance(field, (CharField, TextField)) and not isinstance(field, StreamField)
