# Coordinated release CI

Tests run on Python 3.14 because the ROBERT 2.4.0 backend requires it.
Until that backend is published, `install_backend.py` resolves the reviewed
ROBERT commit in `CHECKML_BOOTSTRAP_ROBERT_REF` together with the local
CheckML checkout in one pip transaction. Local bootstrap runs default to the
`update-checkml-public-url` branch when that variable is unset.
Release dependency metadata is unchanged, and
`pip check` still validates the installed pair.

This source fallback is temporary: after ROBERT 2.4.0 is published, the
installer automatically uses the declared PyPI requirement again. The test
job does not publish either project.
