from wagtail.blocks import RichTextBlock, StreamBlock
from wagtail.contrib.typed_table_block.blocks import TypedTableBlock
from wagtail.embeds.blocks import EmbedBlock
from wagtail.images.blocks import ImageBlock


class ArticleBody(StreamBlock):
    """A block for each part that an article can have: `body = StreamField(ArticleBody())`."""

    text = RichTextBlock(
        features=[
            "h2",
            "h3",
            "h4",
            "bold",
            "italic",
            "strikethrough",
            "ol",
            "ul",
            "hr",
            "link",
            "blockquote",
            "code",
        ]
    )
    image = ImageBlock()
    table = TypedTableBlock([("text", RichTextBlock(features=["bold", "italic", "link", "code"]))])
    video = EmbedBlock()
