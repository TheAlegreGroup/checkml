# Developing CheckML

Use Python 3.12 or 3.13. For the coordinated 0.1/2.4.0 development, install the
ROBERT and CheckML checkouts together in one install:

```shell
python -m pip install -e ../robert -e .
python -m pip install pytest pytest-cov build twine
python -m pytest
python -m build
python -m twine check dist/*
```

`robert[optimization]` enables model training and `robert[desktop]` enables the
desktop/chemistry integration tests. They are intentionally absent from the
minimal CheckML CI installation. Import evaluation and reporting directly from
CheckML: `from checkml import checkml`, `from checkml.report import report`,
and `from checkml import report_utils`.
ROBERT requires CheckML for reporting, and CheckML uses ROBERT as its numerical
backend. Resolve the two local packages together before their first PyPI release.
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
4. Publish **ROBERT 2.4.0 first**, then merge the CheckML 0.1 implementation into
   `main`. Enable the server update only after `pip install checkml==0.1` works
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

## First PyPI release: 0.1

The distribution name is `checkml`, so the public installation command is
`pip install checkml`. The version is `0.1` (the Git tag may be `v0.1`).

Create a pending publisher for project **checkml** at
<https://pypi.org/manage/account/publishing/> after connecting this repository to
CircleCI. Use the organization, project and pipeline-definition IDs from CircleCI,
VCS origin `github.com/TheAlegreGroup/checkml`, and VCS ref `refs/heads/main`.
Follow <https://circleci.com/docs/guides/deploy/deploy-to-pypi-registry/>.
The PyPI project is created by the first successful upload; a pending publisher
alone does not reserve the name.

Publish ROBERT 2.4.0 first. CheckML's release guard refuses to publish before its
required backend exists, and uploads only distributions matching the current
CheckML version, even if stale local builds remain in `dist`.

After the first successful release, verify from a fresh environment:

```shell
python -m pip install checkml
checkml --version
python -m pip check
```

The version command should report `CheckML 0.1`.
