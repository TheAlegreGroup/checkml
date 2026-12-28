# Coordinated release CI

Tests run on Python 3.14 because the ROBERT 2.4.0 backend requires it.
Until that backend is published, `install_backend.py` resolves its
`update-checkml-public-url` source branch together with the local CheckML
checkout in one pip transaction. `CHECKML_BOOTSTRAP_ROBERT_REF` can select an
exact reviewed ROBERT commit. Release dependency metadata is unchanged, and
`pip check` still validates the installed pair.

This source fallback is temporary: after ROBERT 2.4.0 is published, the
installer automatically uses the declared PyPI requirement again. The test
job does not publish either project.
