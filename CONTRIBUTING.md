# Developing CheckML

Use Python 3.12 or 3.13. For the coordinated 1.0/2.4.0 development, install the
ROBERT checkout first, then this checkout:

```shell
python -m pip install -e ../robert
python -m pip install -e .
python -m pip install pytest pytest-cov build twine
python -m pytest
python -m build
python -m twine check dist/*
```

`robert[optimization]` enables model training and `robert[desktop]` enables the
desktop/chemistry integration tests. They are intentionally absent from the
minimal CheckML CI installation. Existing imports of `robert.report`,
`robert.report_utils` and `robert.checkml` resolve to the CheckML implementations.
Changes to numerical backend APIs must be coordinated with ROBERT and its pinned
version in `pyproject.toml`.

## CI and release setup (one time)

1. Connect `TheAlegreGroup/checkml` to CircleCI using `.circleci/config.yml`.
2. Import the GitHub repository into Read the Docs using project slug `checkml`
   and `.readthedocs.yaml`. Enable its GitHub webhook and `main` as the default.
3. Configure a pending PyPI trusted publisher for project **checkml**, using the
   CircleCI organization, project and pipeline-definition IDs shown in CircleCI.
   Restrict the publisher to `github.com/TheAlegreGroup/checkml` and
   `refs/heads/main`. Twine >=6.1 performs the CircleCI OIDC exchange. A
   project-scoped `TWINE_PASSWORD` token is an alternative if trusted publishing
   is unavailable; never commit credentials.
4. Publish **ROBERT 2.4.0 first**, then merge the CheckML 1.0 implementation into
   `main`. Enable the server update only after `pip install checkml==1.0` works
   from PyPI. The server and ROBERT existing feature branches are coordinated
   changes; they are not automatically merged by these scripts.

CircleCI runs the independent CheckML/report suite, verifies minimal dependency
metadata and builds the documentation/distributions. Successful pushes to
`main` publish a new version automatically. Existing PyPI versions are skipped;
new releases must increase `src/checkml/_version.py`. Publication requires the
declared ROBERT version to exist on PyPI and never uploads to PyPI in PR jobs.

Before ROBERT 2.4.0 is published, test jobs can bootstrap its coordinated source
branch (`update-checkml-public-url`). Override `CHECKML_BOOTSTRAP_ROBERT_REF` to
test another reviewed ref. The distributed package always requires the PyPI
version; the publishing job never uses this source fallback as a release backend.

## Dependency maintenance

Edit `packaging_dependencies.py` in ROBERT, not a second list in CheckML. Newly
added requirements remain in ROBERT's base automatically. Assign a requirement
to an optional feature only when the base evaluation does not use it. Keep
optional imports inside the functions that use those features. CI checks the
wheel metadata and a full CheckML evaluation in an installation without desktop,
chemistry or optimization dependencies.

Canonical Word report source is `src/checkml/methods_report.py`. The server vendors
a compatibility renderer only for legacy ROBERT backends; maintain that legacy
file independently of current CheckML version labels.

Source uses the `src/checkml` layout so Windows cannot confuse package code
with the root `CHECKML` results directory. Run `pip install -e .` before tests.
Use a separate working directory for evaluations; ROBERT refuses to replace an
output directory containing Python package source.
