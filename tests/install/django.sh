#!/usr/bin/env bash
# Makes a Django site that has no Wagtail, follows the README, and sends it the events of birchseek/integrations.
# Usage: [PORT=8000] django.sh <folder of birchseek/integrations>
set -euo pipefail
port=${PORT:-8000}
integrations=$(realpath "$1")
cd "$(mktemp -d)"
! python -c "import wagtail" 2>/dev/null || { echo "This check needs an environment without Wagtail."; exit 1; }
django-admin startproject mysite .
python manage.py startapp posts
cat > posts/models.py <<'PY'
from django.db import models


class Post(models.Model):
    birchseek_id = models.UUIDField(unique=True)
    title = models.TextField()
    slug = models.SlugField(max_length=255)
    body = models.TextField()
    status = models.CharField(max_length=10)

    def get_absolute_url(self):
        return f"https://example.com/{self.slug}/"
PY
cat > posts/views.py <<'PY'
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
PY
cat > mysite/urls.py <<'PY'
from django.urls import path
from posts.views import BirchSeekView

urlpatterns = [path("birchseek/deliver/", BirchSeekView.as_view())]
PY
printf '\nINSTALLED_APPS += ["posts"]\nBIRCHSEEK_SECRET = "whsec_test"\n' >> mysite/settings.py
python manage.py makemigrations posts --verbosity 0
python manage.py migrate --verbosity 0
python manage.py runserver --noreload $port > server.log 2>&1 &
trap 'kill %1' EXIT
curl -s --retry 20 --retry-connrefused --retry-delay 1 -o /dev/null http://127.0.0.1:$port/
node "$integrations/tools/deliver.mjs" --url http://127.0.0.1:$port/birchseek/deliver/ --secret whsec_test --suite ||
  { tail -n 60 server.log; exit 1; }
