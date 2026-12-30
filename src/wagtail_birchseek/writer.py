from django.conf import settings
from django.db import transaction
from django.db.models import DateTimeField
from django.utils import timezone
from django.utils.html import escape
from django.utils.text import Truncator
from wagtail.fields import RichTextField
from wagtail.models import Page

from .body import body_value
from .fields import FieldMap
from .library import ImageLibrary
from .models import BirchSeekSettings, ImportedArticle
from .receiver import Article, SetupError, Stored


class ArticleWriter:
    """Creates and updates the page of an article."""

    def __init__(self, options: BirchSeekSettings) -> None:
        self._options = options
        self._fields = FieldMap.from_settings()

    def check(self) -> None:
        parent = self._options.parent
        if parent is None:
            raise SetupError("Select a parent page in the BirchSeek settings of Wagtail.")
        if not self._fields.model.can_create_at(parent.specific):
            raise SetupError(
                f"A page of the type {self._fields.model._meta.verbose_name} cannot be under the parent page "
                "in the BirchSeek settings of Wagtail."
            )

    def write(self, article: Article) -> Stored:
        imported = ImportedArticle.objects.filter(article_id=article.id).first()
        if imported is None:
            self.check()
        # The downloads come first, so that the transaction is short.
        content = self._content(article)
        with transaction.atomic():
            if imported is None:
                page = self._create(article, content)
                ImportedArticle.objects.create(
                    article_id=article.id, page=page, schema=article.schema
                )
            else:
                page = self._update(imported.page.specific, content)
                imported.schema = article.schema
                imported.save()
        return Stored(id=page.pk, published=page.live, url=page.full_url)

    def _content(self, article: Article) -> dict[str, object]:
        """What each delivery replaces."""
        library = ImageLibrary(article)
        body = self._field(self._fields.body)
        content: dict[str, object] = {
            "title": article.title,
            "seo_title": article.seo_title[:255],
            "search_description": article.seo_description,
            self._fields.body: body_value(body, article, library),
        }
        if self._fields.excerpt and article.excerpt:
            content[self._fields.excerpt] = self._excerpt(article.excerpt)
        if self._fields.image and article.featured_image:
            image = library.get(article.featured_image.url, article.featured_image.alt)
            if image:
                content[self._fields.image] = image
        return content

    def _excerpt(self, excerpt: str) -> str:
        field = self._field(self._fields.excerpt)
        if isinstance(field, RichTextField):
            return f"<p>{escape(excerpt)}</p>"
        return Truncator(excerpt).chars(field.max_length) if field.max_length else excerpt

    def _create(self, article: Article, content: dict[str, object]) -> Page:
        parent = self._parent(article.locale)
        page = self._fields.model(slug=_free_slug(parent, article.slug), live=False, **content)
        if self._fields.tags:
            getattr(page, self._fields.tags).add(*article.tags)
        if self._fields.date:
            moment = timezone.localtime(article.published_at)
            is_time = isinstance(self._field(self._fields.date), DateTimeField)
            setattr(page, self._fields.date, moment if is_time else moment.date())
        if self._fields.author:
            limit = self._field(self._fields.author).max_length
            setattr(page, self._fields.author, article.author[:limit])
        parent.add_child(instance=page)
        revision = page.save_revision(log_action=True)
        if self._options.publish:
            revision.publish()
            page.refresh_from_db()
        return page

    def _update(self, page: Page, content: dict[str, object]) -> Page:
        """A live page stays live, and the changes that a person did not publish yet stay a draft."""
        draft = page.latest_revision if page.has_unpublished_changes else None
        if page.live:
            _fill(page, content).save_revision(log_action=True).publish()
        if draft or not page.live:
            latest = draft.as_object() if draft else page
            _fill(latest, content).save_revision(log_action=True)
        page.refresh_from_db()
        return page

    def _parent(self, locale: str) -> Page:
        """The parent page, or its translation in the language of the article."""
        parent = self._options.parent
        if getattr(settings, "WAGTAIL_I18N_ENABLED", False):
            for code in (locale, locale.split("-")[0]):
                translation = (
                    parent.get_translations(inclusive=True)
                    .filter(locale__language_code__iexact=code)
                    .first()
                )
                if translation:
                    return translation.specific
        return parent.specific

    def _field(self, name: str):
        return self._fields.model._meta.get_field(name)


def _fill(page: Page, content: dict[str, object]) -> Page:
    for name, value in content.items():
        setattr(page, name, value)
    return page


def _free_slug(parent: Page, slug: str) -> str:
    base = slug[:240]
    taken = set(parent.get_children().filter(slug__startswith=base).values_list("slug", flat=True))
    free, number = base, 2
    while free in taken:
        free, number = f"{base}-{number}", number + 1
    return free
