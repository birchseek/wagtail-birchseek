import html
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Any

from django.utils.dateparse import parse_date, parse_datetime


class InvalidPayload(ValueError):
    """The body is signed but is not an article. The message is safe to send back."""


@dataclass(frozen=True, slots=True)
class Image:
    url: str
    alt: str
    width: int | None
    height: int | None
    sha256: str
    """The hash of the file, or an empty string."""


@dataclass(frozen=True, slots=True)
class Video:
    """The YouTube video of an article. The body has its player already."""

    id: str
    title: str
    url: str
    embed_url: str


@dataclass(frozen=True, slots=True)
class Question:
    question: str
    answer: str


@dataclass(frozen=True, slots=True)
class Citation:
    """A claim of the article and the page that it cites."""

    claim: str
    source_url: str
    source_title: str
    quote: str
    """Text that BirchSeek found word for word on the source page, or an empty string."""
    status: str


@dataclass(frozen=True, slots=True)
class Article:
    """An article from BirchSeek. The body has no opening h1 with the title, because the page prints the title."""

    id: uuid.UUID
    """The same article has the same ID in each delivery."""
    title: str
    slug: str
    html: str
    markdown: str
    excerpt: str
    seo_title: str
    seo_description: str
    keyword: str
    locale: str
    author: str
    tags: list[str]
    published_at: datetime
    refreshed_on: date | None
    """The day of the last refresh, or None before the first one."""
    featured_image: Image | None
    """The body does not contain it."""
    images: list[Image]
    """The images that are in the body."""
    video: Video | None
    faq: list[Question]
    citations: list[Citation]
    schema: dict[str, Any]
    """The JSON-LD graph. It can be empty."""
    data: Mapping[str, Any]
    """The article as BirchSeek sent it."""

    @classmethod
    def from_payload(cls, data: object) -> "Article":
        """Reads the key "article" of the payload."""
        if not isinstance(data, dict):
            raise InvalidPayload("The article is missing.")
        try:
            article_id = uuid.UUID(_text(data, "id"))
        except ValueError:
            raise InvalidPayload("article.id is not a UUID.") from None
        for field in ("title", "slug", "html", "markdown"):
            if not _text(data, field):
                raise InvalidPayload(f"article.{field} is missing.")

        title = _text(data, "title")
        meta = _map(data, "meta")
        images = [_image(row) for row in _rows(data, "images")]
        return cls(
            id=article_id,
            title=title,
            slug=_text(data, "slug"),
            html=_without_title(_HTML_HEADING, _text(data, "html"), title),
            markdown=_without_title(_MARKDOWN_HEADING, _text(data, "markdown"), title),
            excerpt=_text(data, "excerpt"),
            seo_title=_text(meta, "title") or title,
            seo_description=_text(meta, "description"),
            keyword=_text(data, "keyword"),
            locale=_text(data, "locale") or "en",
            author=_text(data, "author"),
            tags=_tags(data),
            published_at=_published_at(data),
            refreshed_on=_date(data, "updated_date"),
            featured_image=_image(_map(data, "featured_image")),
            images=[image for image in images if image],
            video=_video(_map(data, "video")),
            faq=[
                Question(_text(row, "question"), _text(row, "answer")) for row in _rows(data, "faq")
            ],
            citations=[_citation(row) for row in _rows(data, "citations")],
            schema=_map(data, "schema"),
            data=data,
        )


_HTML_HEADING = re.compile(r"\s*<h1\b[^>]*>(?P<title>.*?)</h1>\s*", re.IGNORECASE | re.DOTALL)
_MARKDOWN_HEADING = re.compile(r"\s*#[ \t]+(?P<title>\S[^\r\n]*?)(?:[ \t]+#+)?[ \t]*(?:[\r\n]+|$)")


def _without_title(heading: re.Pattern[str], body: str, title: str) -> str:
    match = heading.match(body)
    if not match:
        return body
    text = match["title"]
    if heading is _HTML_HEADING:
        text = re.sub(r"<[^>]*>", "", text)
    return body[match.end() :] if _normalize(text) == _normalize(title) else body


def _normalize(text: str) -> str:
    return html.unescape(text).strip().casefold()


def _text(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key)
    return value.strip() if isinstance(value, str) else ""


def _number(data: Mapping[str, Any], key: str) -> int | None:
    value = data.get(key)
    return value if isinstance(value, int) else None


def _map(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def _rows(data: Mapping[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _tags(data: Mapping[str, Any]) -> list[str]:
    value = data.get("tags")
    tags = value if isinstance(value, list) else []
    return list(dict.fromkeys(tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()))


def _date(data: Mapping[str, Any], key: str) -> date | None:
    try:
        return parse_date(_text(data, key))
    except ValueError:
        return None


def _published_at(data: Mapping[str, Any]) -> datetime:
    try:
        moment = parse_datetime(_text(data, "published_at"))
    except ValueError:
        moment = None
    if moment is None:
        day = _date(data, "publish_date")
        moment = datetime.combine(day, time()) if day else datetime.now(timezone.utc)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _image(row: Mapping[str, Any]) -> Image | None:
    url = _text(row, "url")
    sha256 = _text(row, "sha256").lower()
    if not url:
        return None
    return Image(
        url=url,
        alt=_text(row, "alt"),
        width=_number(row, "width"),
        height=_number(row, "height"),
        sha256=sha256 if re.fullmatch(r"[0-9a-f]{64}", sha256) else "",
    )


def _video(row: Mapping[str, Any]) -> Video | None:
    video_id = _text(row, "video_id")
    if not video_id:
        return None
    return Video(video_id, _text(row, "title"), _text(row, "url"), _text(row, "embed_url"))


def _citation(row: Mapping[str, Any]) -> Citation:
    is_quote = _text(row, "verification_method") == "substring"
    return Citation(
        claim=_text(row, "claim_text"),
        source_url=_text(row, "source_url"),
        source_title=_text(row, "source_title"),
        quote=_text(row, "source_quote") if is_quote else "",
        status=_text(row, "verification_status"),
    )
