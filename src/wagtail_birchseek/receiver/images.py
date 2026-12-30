import hashlib
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOST = "api.birchseek.com"
MAX_BYTES = 10 * 1024 * 1024
TIMEOUT_SECONDS = 10
EXTENSIONS = {
    "image/webp": "webp",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/avif": "avif",
}


class ImageError(Exception):
    """The image is not one that a site may copy, or the download failed."""


@dataclass(frozen=True, slots=True)
class ImageFile:
    content: bytes
    sha256: str
    extension: str

    @property
    def name(self) -> str:
        """The same file always has the same name."""
        return f"{self.sha256}.{self.extension}"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_opener = build_opener(_NoRedirect)


def is_birchseek_image(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc == HOST


def download_image(url: str) -> ImageFile:
    """Gets an image from BirchSeek: no other host, no redirects, 10 MB and 10 seconds at most."""
    if not is_birchseek_image(url):
        raise ImageError("The address is not one of a BirchSeek image.")

    deadline = time.monotonic() + TIMEOUT_SECONDS
    request = Request(
        url,
        headers={"Accept": ", ".join(EXTENSIONS), "User-Agent": "birchseek-receiver"},
    )
    content = bytearray()
    try:
        with _opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            extension = EXTENSIONS.get(response.headers.get_content_type())
            if response.status != 200 or extension is None:
                raise ImageError("The answer is not an allowed image type.")
            while chunk := response.read(64 * 1024):
                content += chunk
                if len(content) > MAX_BYTES:
                    raise ImageError("The file is larger than 10 MB.")
                if time.monotonic() > deadline:
                    raise ImageError("The download took longer than 10 seconds.")
    except (URLError, OSError) as error:
        raise ImageError(f"The download failed: {error}") from error
    return ImageFile(bytes(content), hashlib.sha256(content).hexdigest(), extension)
