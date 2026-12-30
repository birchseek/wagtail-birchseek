# Contributing

Open an issue before a large change. In a pull request, say what changed and how you tested it.

```sh
uv venv && uv pip install -e . ruff mypy
uv run --no-sync python manage.py test
uv run --no-sync ruff check . && uv run --no-sync ruff format --check .
uv run --no-sync mypy
```

`python manage.py demo` makes a test site with the user `admin`, password `admin`, and the secret `whsec_test`.
`python manage.py runserver` starts it. To send it a signed article, use `tools/deliver.mjs` of
[birchseek/integrations](https://github.com/birchseek/integrations). Its `CONTRACT.md` has the rules that each
receiver follows.

For a release, change the version in `src/wagtail_birchseek/__init__.py` and push. `publish.yml` publishes it.

The package is under the [MIT license](LICENSE). Before we can merge your pull request, you must agree to the
[Contributor License Agreement](CONTRIBUTOR_LICENSE_AGREEMENT.md): tick its box in the pull request description.
