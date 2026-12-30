from . import __version__
from .models import BirchSeekSettings
from .receiver import Article, ReceiverView, Stored
from .receiver.views import KEEP_DELIVERIES
from .writer import ArticleWriter


class DeliverView(ReceiverView):
    """The endpoint of a Wagtail site: https://example.com/birchseek/deliver/"""

    receiver = f"wagtail/{__version__}"

    @property
    def options(self) -> BirchSeekSettings:
        return BirchSeekSettings.for_request(self.request)

    def get_secret(self) -> str:
        return self.options.secret

    def check_setup(self) -> None:
        ArticleWriter(self.options).check()

    def save_article(self, article: Article) -> Stored:
        return ArticleWriter(self.options).write(article)

    def find_answer(self, delivery_id: str) -> dict[str, str] | None:
        delivery = self._deliveries.filter(delivery_id=delivery_id).first()
        return delivery and delivery.answer

    def save_answer(self, delivery_id: str, article: Article, answer: dict[str, str]) -> None:
        self._save_delivery(delivery_id, title=article.title, answer=answer, error="")

    def save_failure(self, delivery_id: str, article: Article, error: Exception) -> None:
        self._save_delivery(delivery_id, title=article.title, answer=None, error=str(error)[:1000])

    @property
    def _deliveries(self):
        return self.options.site.birchseek_deliveries

    def _save_delivery(self, delivery_id: str, **values) -> None:
        self._deliveries.update_or_create(delivery_id=delivery_id[:64], defaults=values)
        old = self._deliveries.values_list("pk", flat=True)[KEEP_DELIVERIES:]
        self._deliveries.filter(pk__in=list(old)).delete()
