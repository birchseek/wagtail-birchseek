import logging
import time
from io import BytesIO

from django.core.files.images import ImageFile as DjangoImageFile
from django.db import transaction
from wagtail.images import get_image_model
from wagtail.images.models import AbstractImage

from .receiver import Article, ImageFile, download_image, is_birchseek_image

logger = logging.getLogger("birchseek")

# BirchSeek waits 30 seconds for the answer, and the last download can start at the end of this time.
TOTAL_SECONDS = 15


class ImageLibrary:
    """Copies the images of one article to the Wagtail image library."""

    def __init__(self, article: Article) -> None:
        self._deadline = time.monotonic() + TOTAL_SECONDS
        self._images: dict[str, AbstractImage | None] = {}
        self._hashes = {
            image.url: image.sha256 for image in (article.featured_image, *article.images) if image
        }

    def get(self, url: str, alt: str) -> AbstractImage | None:
        """The copy of an image, or None when it is not from BirchSeek or the copy failed."""
        if url not in self._images:
            self._images[url] = self._copy(url, alt) if is_birchseek_image(url) else None
        return self._images[url]

    def _copy(self, url: str, alt: str) -> AbstractImage | None:
        try:
            if image := _find(self._hashes.get(url, "")):
                return image
            if time.monotonic() > self._deadline:
                raise TimeoutError("There is no time left for this delivery.")
            file = download_image(url)
            return _find(file.sha256) or _create(file, alt)
        except Exception:
            # The article can go without a copy: its page then shows the address of BirchSeek.
            logger.exception("BirchSeek could not copy the image %s", url)
            return None


def _find(sha256: str) -> AbstractImage | None:
    if not sha256:
        return None
    return get_image_model().objects.filter(file__contains=sha256).first()


def _create(file: ImageFile, alt: str) -> AbstractImage:
    image = get_image_model()(
        title=alt[:255] or "Image",
        description=alt[:255],
        file=DjangoImageFile(BytesIO(file.content), name=file.name),
    )
    # A savepoint: a refused image must not break the transaction of a site with ATOMIC_REQUESTS.
    with transaction.atomic():
        image.save()
    return image
