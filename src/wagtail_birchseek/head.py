"""Adds the structured data of an article to the head of its page, and the meta tags that the template does not have."""

import json
import re

from django.http import HttpResponse
from django.utils.html import escape
from wagtail.models import Page

from .fields import FieldMap
from .models import ImportedArticle

_HEAD_END = re.compile(r"</head\s*>", re.IGNORECASE)


def add_head_tags(page: Page, response: HttpResponse) -> None:
    fields = FieldMap.from_settings()
    if response.streaming or response.status_code != 200 or not isinstance(page, fields.model):
        return
    imported = ImportedArticle.objects.filter(page_id=page.pk).first()
    if imported is None:
        return

    html = response.content.decode(response.charset)
    end = _HEAD_END.search(html)
    if end is None:
        return
    tags = _missing_tags(html[: end.start()], page, fields)
    if imported.schema:
        data = json.dumps(imported.schema, ensure_ascii=False).replace("<", "\\u003c")
        tags.append(f'<script type="application/ld+json">{data}</script>')
    response.content = html[: end.start()] + "\n".join(tags) + "\n" + html[end.start() :]


def _missing_tags(head: str, page: Page, fields: FieldMap) -> list[str]:
    image = getattr(page, fields.image) if fields.image else None
    image_url = image.get_rendition("width-1200|format-jpeg").url if image else ""
    if image_url.startswith("/"):
        image_url = page.get_site().root_url + image_url
    values = {
        "description": page.search_description,
        "og:type": "article",
        "og:title": page.seo_title or page.title,
        "og:description": page.search_description,
        "og:url": page.full_url,
        "og:image": image_url,
        "og:image:alt": image.default_alt_text if image else "",
        "twitter:card": "summary_large_image" if image else "",
    }
    tags = []
    if not re.search(r"""<link[^>]+rel=["']?canonical\b""", head, re.IGNORECASE):
        tags.append(f'<link rel="canonical" href="{escape(page.full_url)}">')
    for name, content in values.items():
        attribute = "property" if name.startswith("og:") else "name"
        present = rf"""<meta[^>]+{attribute}=["']?{name}["'\s>]"""
        if content and not re.search(present, head, re.IGNORECASE):
            tags.append(f'<meta {attribute}="{name}" content="{escape(content)}">')
    return tags
