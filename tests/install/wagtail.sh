#!/usr/bin/env bash
# Makes a new site with `wagtail start`, follows the README, and sends it the events of birchseek/integrations.
# Usage: wagtail.sh <folder of birchseek/integrations>
set -euo pipefail
integrations=$(realpath "$1")
here=$(dirname "$(realpath "$0")")
cd "$(mktemp -d)"
wagtail start mysite >/dev/null
cd mysite
mkdir -p blog/migrations blog/templates/blog
touch blog/__init__.py blog/migrations/__init__.py
cp "$here/blog_models.py" blog/models.py
cp "$here/blog_page.html" blog/templates/blog/blog_page.html
cat >> mysite/settings/base.py <<'PY'

INSTALLED_APPS = [
    "blog",
    "wagtail_birchseek",
    "wagtail.contrib.settings",
    "wagtail.contrib.typed_table_block",
    *INSTALLED_APPS,
]
BIRCHSEEK = {"PAGE_MODEL": "blog.BlogPage"}
PY
sed -i 's|^urlpatterns = \[|urlpatterns = [\n    path("birchseek/", include("wagtail_birchseek.urls")),|' mysite/urls.py
python manage.py makemigrations blog
python manage.py makemigrations --check
python manage.py migrate --verbosity 0
python manage.py check
python manage.py runserver --noreload 8000 > server.log 2>&1 &
trap 'kill %1' EXIT
curl -s --retry 20 --retry-connrefused --retry-delay 1 -o /dev/null http://127.0.0.1:8000/

for publish in False True; do
  python manage.py shell --verbosity 0 -c "
from wagtail.models import Page, Site
from wagtail_birchseek.models import BirchSeekSettings
Site.objects.update(hostname='127.0.0.1', port=8000)
BirchSeekSettings.objects.update_or_create(site=Site.objects.get(), defaults={
    'secret': 'whsec_test', 'parent': Site.objects.get().root_page, 'publish': $publish})
"
  node "$integrations/tools/deliver.mjs" --url http://127.0.0.1:8000/birchseek/deliver/ --secret whsec_test --suite ||
    { tail -n 60 server.log; exit 1; }
done
