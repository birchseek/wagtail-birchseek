# BirchSeek for Wagtail

Receives articles from [BirchSeek](https://birchseek.com) and saves them as Wagtail pages. BirchSeek writes SEO
articles and checks each claim against its source. Article delivery needs a paid BirchSeek plan.

Wagtail 7.4, 8.0 and 8.1, Django 5.2 or later, Python 3.10 or later. Your site must use https. A Django site
with no Wagtail can use the [receiver](#django-without-wagtail) alone.

![The settings in the Wagtail admin](https://raw.githubusercontent.com/birchseek/wagtail-birchseek/main/store/screenshot-1-settings.png)

## Install

```sh
pip install wagtail-birchseek
```

```python
# settings.py
INSTALLED_APPS = [
    "wagtail_birchseek",
    "wagtail.contrib.settings",
    "wagtail.contrib.typed_table_block",  # for the ready body
    # ...
]
BIRCHSEEK = {"PAGE_MODEL": "blog.BlogPage"}

# urls.py
urlpatterns = [
    # ...
    path("birchseek/", include("wagtail_birchseek.urls")),
    path("", include(wagtail_urls)),  # stays last
]
```

Run `python manage.py migrate`. `python manage.py check` names what is missing.

1. In the Wagtail admin, open **Settings > BirchSeek** and copy the endpoint URL.
2. In BirchSeek, add a **Webhook** connector with that URL. BirchSeek shows a signing secret.
3. In Wagtail, paste the secret, select the parent page for new articles, and save.
4. In BirchSeek, click **Send a test**.

## The page model

The package uses the fields that your page model has. It finds them by name and type:

| BirchSeek | Key | Field names | Field types |
| --- | --- | --- | --- |
| Text | `body` | `body`, `content`, `text` | StreamField with a rich text block, RichTextField, TextField (gets Markdown) |
| Excerpt | `excerpt` | `intro`, `introduction`, `excerpt`, `summary`, `teaser`, `subtitle` | CharField, TextField, RichTextField |
| Featured image | `image` | `hero_image`, `header_image`, `featured_image`, `feed_image`, `main_image`, `cover_image`, `image` | ForeignKey to the image model |
| Tags | `tags` | `tags` | ClusterTaggableManager |
| Publish date | `date` | `date`, `publish_date`, `published_date`, `date_published`, `post_date` | DateField, DateTimeField |
| Author | `author` | `author`, `author_name` | CharField, TextField |

Only the field for the text is necessary. To use another field, give its name. `None` turns a part off:

```python
BIRCHSEEK = {
    "PAGE_MODEL": "blog.BlogPage",
    "FIELDS": {"body": "article_body", "excerpt": None},
}
```

The SEO title and description go to the fields that each Wagtail page has. Images go to the image library, with
their alt text as the description. When a required field of your model has no value from BirchSeek, Wagtail refuses
the page, and the settings screen shows the error.

## A ready body

```python
from wagtail_birchseek.blocks import ArticleBody


class BlogPage(Page):
    body = StreamField(ArticleBody())
```

`ArticleBody` has a block for text, images, tables and videos. A StreamField of your own works too: the package
puts each part in the first block of the same type (`RichTextBlock`, `ImageBlock` or `ImageChooserBlock`,
`TypedTableBlock` or `TableBlock`, `EmbedBlock`). A part with no block of its own goes in the rich text. In that
case the page shows a table, but the rich text editor of Wagtail removes it when a person edits the block.

The YouTube player comes from `www.youtube-nocookie.com`.

## The page

The text from BirchSeek starts with the title as an h1. The package takes this heading out, because your template
prints the title. It keeps a different h1.

The package puts the structured data (JSON-LD) in the head of the page. Your templates need no change. It also adds
the meta description, the canonical link and the Open Graph tags that the page does not have.

New articles are drafts. Turn on **Publish at once** to change this. On a site with more than one language, an
article goes under the translation of the parent page in its language. On an install with more than one site, each
site has its own settings and its own connector.

## Updates of an article

BirchSeek sends an article again after a refresh. The package then replaces the title, the text, the excerpt, the
images, the SEO fields and the structured data. It keeps the status, the author, the tags, the slug, the date and
each other field. A live page stays live. Changes that you did not publish yet stay a draft. When you delete the
page, the next delivery makes it again.

## Django without Wagtail

`wagtail_birchseek.receiver` has the signature check, the article type and a view, and imports only Django. Install
the package without Wagtail:

```sh
pip install --no-deps wagtail-birchseek
```

```python
# views.py
from django.conf import settings
from wagtail_birchseek.receiver import Article, ReceiverView, Stored

from .models import Post


class BirchSeekView(ReceiverView):
    def get_secret(self) -> str:
        return settings.BIRCHSEEK_SECRET

    def save_article(self, article: Article) -> Stored:
        post, created = Post.objects.update_or_create(
            birchseek_id=article.id,
            defaults={"title": article.title, "body": article.html},
            create_defaults={
                "title": article.title,
                "body": article.html,
                "slug": article.slug,
                "status": "draft",
            },
        )
        return Stored(id=post.pk, published=post.status == "live", url=post.get_absolute_url())


# urls.py
from django.urls import path

from .views import BirchSeekView

urlpatterns = [
    # ...
    path("birchseek/deliver/", BirchSeekView.as_view()),
]
```

- `Article` also has `markdown`, `excerpt`, `seo_title`, `seo_description`, `keyword`, `locale`, `author`, `tags`,
  `published_at`, `refreshed_on`, `featured_image`, `images`, `video`, `faq`, `citations` and `schema`.
- The view keeps the answers to the last 100 deliveries in the default cache, so a repeated delivery does not call
  `save_article` again. Use a cache that all processes share.
- `download_image(url)` gets an image from BirchSeek: `content`, `sha256`, `extension` and `name`.
- `verify_signature(body, header, secret)` is the check alone.

`wagtail_birchseek` does not go in `INSTALLED_APPS` of such a site.

## Security

- A request needs a valid HMAC-SHA256 signature that is not older than 5 minutes.
- HTML goes through Wagtail's own filter. It takes out scripts, frames and event attributes. Only YouTube embeds stay.
- The package downloads images from `api.birchseek.com` only: https, no redirects, 10 MB and 10 seconds at most, and
  only WebP, PNG, JPEG, GIF or AVIF. It makes no other external request.
- The database has the signing secret as plain text. The settings screen does not show a saved secret.

Mail security reports to contact@birchseek.com. Do not open a public issue.

## Problems

**Last delivery** on the settings screen shows the result of the last article. The details are in the logger
`birchseek`.

- `401`: the secret is not the one of this connector, or the clock of the server is wrong.
- `404`: the URL pattern of the package is after `wagtail_urls`.
- An image still has an `api.birchseek.com` address: the copy failed. The next delivery tries again.
- The address of a page starts with `http://localhost`: set the host name and port 443 in **Settings > Sites**.

## Star History

<a href="https://gitdebt.com/birchseek/wagtail-birchseek?ref=readme">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.gitdebt.com/api/repos/birchseek/wagtail-birchseek/chart.svg?theme=dark&animate=1" />
    <img alt="Cumulative GitHub stars for birchseek/wagtail-birchseek over time" src="https://api.gitdebt.com/api/repos/birchseek/wagtail-birchseek/chart.svg?theme=light&animate=1" />
  </picture>
</a>

## Contributors

<a href="https://gitdebt.com/birchseek/wagtail-birchseek?ref=readme">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.gitdebt.com/api/repos/birchseek/wagtail-birchseek/stats/contributors.svg?theme=dark&animate=1" />
    <img alt="Everyone who has landed commits in birchseek/wagtail-birchseek, ranked by commit count" src="https://api.gitdebt.com/api/repos/birchseek/wagtail-birchseek/stats/contributors.svg?theme=light&animate=1" />
  </picture>
</a>

Read [CONTRIBUTING.md](https://github.com/birchseek/wagtail-birchseek/blob/main/CONTRIBUTING.md) before you open a
pull request.

## License

[MIT](https://github.com/birchseek/wagtail-birchseek/blob/main/LICENSE)
