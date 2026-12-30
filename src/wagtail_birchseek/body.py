"""Turns the HTML of an article into the value of a body field."""

import re
from typing import Any

from bs4 import BeautifulSoup, NavigableString, Tag
from wagtail.blocks import CharBlock, RichTextBlock, StreamBlock, TextBlock
from wagtail.contrib.table_block.blocks import TableBlock
from wagtail.contrib.typed_table_block.blocks import TypedTable, TypedTableBlock
from wagtail.embeds.blocks import EmbedBlock
from wagtail.embeds.embeds import get_embed_hash
from wagtail.embeds.models import Embed
from wagtail.fields import RichTextField, StreamField
from wagtail.images.blocks import ImageBlock, ImageChooserBlock
from wagtail.rich_text import RichText
from wagtail.whitelist import (
    DEFAULT_ELEMENT_RULES,
    Whitelister,
    allow_without_attributes,
    attribute_rule,
)

from .library import ImageLibrary
from .receiver import Article, SetupError

_VIDEO = re.compile(r"https://www\.youtube-nocookie\.com/embed/([\w-]{11})(?![\w-])")


class _ArticleFilter(Whitelister):
    element_rules = {
        **DEFAULT_ELEMENT_RULES,
        **dict.fromkeys(
            (
                "blockquote",
                "caption",
                "code",
                "pre",
                "s",
                "table",
                "tbody",
                "td",
                "th",
                "thead",
                "tr",
            ),
            allow_without_attributes,
        ),
        "embed": attribute_rule(
            {"embedtype": True, "id": True, "format": True, "alt": True, "url": True}
        ),
    }


def body_value(field: Any, article: Article, library: ImageLibrary) -> Any:
    if isinstance(field, StreamField):
        return _Stream(field.stream_block, library).convert(article.html)
    if isinstance(field, RichTextField):
        return _rich_text(BeautifulSoup(article.html, "html.parser"), library)
    return _markdown(article, library)


def _markdown(article: Article, library: ImageLibrary) -> str:
    def replace(match: re.Match[str]) -> str:
        image = library.get(match["url"], re.sub(r"\\(.)", r"\1", match["alt"]))
        return f"![{match['alt']}]({image.file.url}" if image else match[0]

    pattern = r"!\[(?P<alt>(?:\\.|[^\]\\])*)\]\((?P<url>https://[^\s)]+)"
    return re.sub(pattern, replace, article.markdown)


def _rich_text(soup: BeautifulSoup, library: ImageLibrary) -> str:
    """The format in which Wagtail saves rich text: images and videos are `embed` elements."""
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    for frame in soup.find_all("iframe"):
        if url := _video_url(frame):
            _replace(soup, frame, embedtype="media", url=url)
        else:
            frame.decompose()
    for tag in soup.find_all("img"):
        alt = tag.get("alt", "")
        if image := library.get(tag.get("src", ""), alt):
            _replace(soup, tag, embedtype="image", id=str(image.pk), format="fullwidth", alt=alt)
    return _ArticleFilter().clean(str(soup)).strip()


def _replace(soup: BeautifulSoup, tag: Tag, **attributes: str) -> None:
    # The editor reads an embed only outside a paragraph.
    target = tag.parent if _is_alone(tag) else tag
    target.replace_with(soup.new_tag("embed", attrs=attributes))


def _is_alone(tag: Tag) -> bool:
    parent = tag.parent
    return (
        parent.name == "p" and not parent.get_text(strip=True) and len(parent.find_all(True)) == 1
    )


def _video_url(frame: Tag) -> str | None:
    """The address of the video, with its player saved, so that Wagtail does not ask YouTube for one."""
    match = _VIDEO.match(frame.get("src", ""))
    if not match:
        return None
    url = f"https://www.youtube.com/watch?v={match[1]}"
    player = BeautifulSoup("", "html.parser").new_tag(
        "iframe",
        attrs={
            "src": match[0],
            "title": frame.get("title", ""),
            "width": "560",
            "height": "315",
            "loading": "lazy",
            "allow": "accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share",
            "referrerpolicy": "strict-origin-when-cross-origin",
            "allowfullscreen": "",
        },
    )
    Embed.objects.get_or_create(
        hash=get_embed_hash(url),
        defaults={
            "url": url,
            "type": "video",
            "html": str(player),
            "title": frame.get("title", ""),
            "provider_name": "YouTube",
            "thumbnail_url": f"https://i.ytimg.com/vi/{match[1]}/hqdefault.jpg",
            "width": 560,
            "height": 315,
        },
    )
    return url


class _Stream:
    """Splits the text between the blocks that the field has. A part with no block of its own stays in the text."""

    def __init__(self, stream: StreamBlock, library: ImageLibrary) -> None:
        self._library = library
        self._blocks = stream.child_blocks
        self._text = self._name(RichTextBlock)
        self._image = self._name(ImageBlock) or self._name(ImageChooserBlock)
        self._video = self._name(EmbedBlock)
        self._table = self._name(TypedTableBlock) or self._name(TableBlock)
        if self._text is None:
            raise SetupError("The StreamField for the text has no rich text block.")

    def _name(self, kind: type) -> str | None:
        return next(
            (name for name, block in self._blocks.items() if isinstance(block, kind)),
            None,
        )

    def convert(self, html: str) -> list[tuple[str, Any]]:
        soup = BeautifulSoup(html, "html.parser")
        blocks: list[tuple[str, Any]] = []
        text: list[str] = []

        def flush() -> None:
            part = _rich_text(BeautifulSoup("".join(text), "html.parser"), self._library)
            if part:
                blocks.append((self._text, RichText(part)))
            text.clear()

        for node in list(soup.contents):
            block = self._own_block(node)
            if block:
                flush()
                blocks.append(block)
            else:
                text.append(str(node))
        flush()
        return blocks

    def _own_block(self, node: Any) -> tuple[str, Any] | None:
        if isinstance(node, NavigableString):
            return None
        media = node.find(["img", "iframe"]) if node.name == "p" else node
        if media is not None and (media is node or _is_alone(media)):
            if media.name == "img" and self._image:
                return self._image_block(media)
            if media.name == "iframe" and self._video and (url := _video_url(media)):
                return self._video, self._blocks[self._video].to_python(url)
        if node.name == "table" and self._table:
            return self._table_block(node)
        return None

    def _image_block(self, tag: Tag) -> tuple[str, Any] | None:
        alt = tag.get("alt", "")
        image = self._library.get(tag.get("src", ""), alt)
        if image is None:
            return None
        image.contextual_alt_text = alt
        image.decorative = not alt
        return self._image, image

    def _table_block(self, table: Tag) -> tuple[str, Any] | None:
        rows = [row.find_all(["th", "td"]) for row in table.find_all("tr")]
        width = max(map(len, rows), default=0)
        if not width:
            return None
        has_heading = all(cell.name == "th" for cell in rows[0])
        heading = [_plain(cell) for cell in rows[0]] if has_heading else []
        heading += [""] * (width - len(heading))
        block = self._blocks[self._table]

        if isinstance(block, TableBlock):
            data = [[_plain(cell) for cell in row] + [""] * (width - len(row)) for row in rows]
            return self._table, {
                "data": data,
                "first_row_is_table_header": has_heading,
                "first_col_is_header": False,
                "table_header_choice": "row" if has_heading else "neither",
            }

        cell_block = _cell_block(block)
        if cell_block is None:
            return None
        is_rich = isinstance(cell_block, RichTextBlock)

        def value(cell: Tag | None) -> Any:
            if not is_rich:
                return _plain(cell) if cell else ""
            inner = cell.decode_contents() if cell else ""
            return RichText(
                _rich_text(BeautifulSoup(f"<p>{inner}</p>", "html.parser"), self._library)
            )

        return self._table, TypedTable(
            columns=[{"block": cell_block, "heading": text} for text in heading],
            row_data=[
                {"values": [value(cell) for cell in [*row, *[None] * (width - len(row))]]}
                for row in rows[has_heading:]
            ],
            caption="",
        )


def _cell_block(block: TypedTableBlock) -> Any:
    for kind in (RichTextBlock, CharBlock, TextBlock):
        for child in block.child_blocks.values():
            if isinstance(child, kind):
                return child
    return None


def _plain(cell: Tag) -> str:
    return " ".join(cell.get_text().split())
