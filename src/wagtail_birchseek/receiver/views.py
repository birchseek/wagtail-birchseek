import json
import logging
from dataclasses import dataclass
from typing import Any

from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.http import HttpRequest, JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from .. import __version__
from .article import Article, InvalidPayload
from .signature import verify_signature

logger = logging.getLogger("birchseek")

KEEP_DELIVERIES = 100


class SetupError(Exception):
    """A setting that the owner of the site must correct. BirchSeek shows the message."""


@dataclass(frozen=True, slots=True)
class Stored:
    """What the site did with an article. BirchSeek starts its index checks when `published` is true."""

    id: str | int
    published: bool = False
    url: str | None = None

    def as_dict(self) -> dict[str, str]:
        answer = {
            "id": str(self.id),
            "status": "published" if self.published else "draft",
        }
        return {**answer, "url": self.url} if self.url else answer


# The signature proves the sender, so there is no CSRF token and no sign-in.
@method_decorator([csrf_exempt, login_not_required], name="dispatch")
class ReceiverView(View):
    """The endpoint that BirchSeek posts to. Write `get_secret` and `save_article` in a subclass."""

    http_method_names = ["post"]
    receiver = f"django/{__version__}"

    def get_secret(self) -> str:
        """The signing secret of the Webhook connector."""
        raise NotImplementedError

    def save_article(self, article: Article) -> Stored:
        """Creates or updates the entry with the key `article.id`. An error makes BirchSeek try again later."""
        raise NotImplementedError

    def check_setup(self) -> None:
        """Runs for **Send a test** in BirchSeek. Raise a SetupError when an article cannot be saved."""

    def find_answer(self, delivery_id: str) -> dict[str, str] | None:
        """The answer to a delivery that the site already handled."""
        return cache.get("birchseek:deliveries", {}).get(delivery_id)

    def save_answer(self, delivery_id: str, article: Article, answer: dict[str, str]) -> None:
        answers = {**cache.get("birchseek:deliveries", {}), delivery_id: answer}
        cache.set(
            "birchseek:deliveries",
            dict(list(answers.items())[-KEEP_DELIVERIES:]),
            timeout=None,
        )

    def save_failure(self, delivery_id: str, article: Article, error: Exception) -> None:
        """Runs after each error of `save_article`. The log has the error already."""

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> JsonResponse:
        signature = request.headers.get("X-BirchSeek-Signature", "")
        if not verify_signature(request.body, signature, self.get_secret()):
            return _refuse(401, "The signature is not valid.")
        try:
            payload = json.loads(request.body)
        except ValueError:
            return _refuse(400, "The body is not valid JSON.")
        event = payload.get("event") if isinstance(payload, dict) else None
        if event == "ping":
            return _answer({"receiver": self.receiver})
        if event != "article.published":
            return _refuse(400, "The event is not known.")
        try:
            article = Article.from_payload(payload.get("article"))
            if payload.get("test") is True:
                self.check_setup()
                return _answer({"test": True})
        except InvalidPayload as error:
            return _refuse(400, str(error))
        except SetupError as error:
            return _refuse(500, str(error))
        return self._save(article, request.headers.get("X-BirchSeek-Delivery-Id", ""))

    def _save(self, article: Article, delivery_id: str) -> JsonResponse:
        try:
            answer = self.find_answer(delivery_id) if delivery_id else None
            if answer is None:
                answer = self.save_article(article).as_dict()
                if delivery_id:
                    self.save_answer(delivery_id, article, answer)
            return _answer(answer)
        except Exception as error:
            logger.exception("BirchSeek could not save the article %s", article.id)
            self.save_failure(delivery_id, article, error)
            message = (
                str(error)
                if isinstance(error, SetupError)
                else "The site could not save the article."
            )
            return _refuse(500, message)


def _answer(body: dict[str, Any]) -> JsonResponse:
    return JsonResponse({"ok": True, **body}, headers={"Cache-Control": "no-store"})


def _refuse(status: int, error: str) -> JsonResponse:
    return JsonResponse(
        {"ok": False, "error": error},
        status=status,
        headers={"Cache-Control": "no-store"},
    )
