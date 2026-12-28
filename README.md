# CheckML

[![CircleCI](https://dl.circleci.com/status-badge/img/gh/TheAlegreGroup/checkml/tree/main.svg?style=shield)](https://app.circleci.com/pipelines/github/TheAlegreGroup/checkml)
[![Read the Docs](https://img.shields.io/readthedocs/checkml?label=Read%20the%20Docs&logo=readthedocs)](https://checkml.readthedocs.io/)
[![PyPI](https://img.shields.io/pypi/v/checkml)](https://pypi.org/project/checkml/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

CheckML evaluates an existing machine-learning model using its final descriptor
CSV and exact estimator configuration. It records interpolation and boundary
robustness scores, validation diagnostics, warnings, and publication-ready PDF
and editable Word methods reports.

**Version 0.1** is the first independent CheckML package. Its numerical backend
is **ROBERT 2.4.0**. Earlier CheckML functionality was distributed inside ROBERT.

## Installation

Use Python 3.14 in a fresh environment compatible with the ROBERT backend:

```shell
pip install checkml
checkml --version
checkml -h
```

For an optional ready-made conda environment, use
[environment/env_checkml.yaml](environment/env_checkml.yaml):

```shell
conda env create -f environment/env_checkml.yaml
conda activate checkml
checkml -h
```

To use a downloaded copy, run `conda env create -f env_checkml.yaml` in its folder.
See the [installation guide](https://checkml.readthedocs.io/en/latest/installation.html)
for the optional desktop interface and manual setup.

PDF generation uses pip-installed ReportLab/PyMuPDF and bundled report fonts on
Linux, macOS and Windows. No separate Pango, GLib or GTK installation is needed.
Historical releases using WeasyPrint retain their original native requirements.
The optional desktop interface is installed with `pip install 'checkml[desktop]'`;
running `checkml` without arguments opens it. The CLI/API installation does not
install Qt, RDKit, Bayesian Optimization, Excel readers or desktop integrations.

## Terminal and Python API

```shell
checkml --csv_name final_descriptors.csv --names Name --y Target_values
checkml --csv_name final_descriptors.csv --names Name --y Target_values --model_params model_params.csv
```

The default estimator is MVL (linear regression). For other estimators, supply
their scikit-learn class and exact hyperparameters in `model_params.csv`, or a
trusted saved model using `--model_file`. Add `--type clas` for classification.

```python
from checkml import checkml

evaluation = checkml(csv_name="final_descriptors.csv", names="Name", y="Target_values")
print(evaluation.score_interpolation, evaluation.score_boundary)
print(evaluation.warnings)
```

PDF and `*_methods.docx` files are written together. Complete the yellow-marked
author fields in the Word report and include its sections in a publication's
Supporting Information. See the [feature selection and leakage guidance](https://checkml.readthedocs.io/en/latest/CheckML/checkml_data_leakage.html).

## Dependencies and project boundaries

CheckML declares **only `robert==2.4.0`** as its required distribution dependency.
ROBERT owns a single dependency catalog and automatically derives the minimal
base and optional optimization, desktop and chemistry groups from it. Future
base requirements are inherited without copying a dependency list into CheckML.
SHAP and its Numba dependency are retained for the complete evaluation.

This repository owns the CheckML workflow, PDF renderer (`report.py` and
`report_utils.py`), Word methods renderer, report assets, documentation and tests.
ROBERT supplies the shared numerical/validation routines, result schema and
selection provenance. ROBERT includes CheckML as a required dependency, while
CheckML uses ROBERT's shared backend. Neither base installation requests
ROBERT's full extra.

The online interface is a separate project:
[checkml-server](https://github.com/TheAlegreGroup/checkml-server), deployed at
[checkml.org](https://www.checkml.org). Model training/selection remains in
[ROBERT](https://github.com/TheAlegreGroup/robert).

## Development and releases

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests, coordinated source installs,
CircleCI, Read the Docs and the first PyPI release. The service badges become
active after the repository is connected to those services.

## License

MIT; see [LICENSE](LICENSE). The original ROBERT copyright notice is retained
for transferred source files.


## CSV-based ROBERT integration

```python
from robert import robert

run = robert(csv_name="training.csv", names="Name", y="Target")
predictions = run.predict(csv_test="new_data.csv")
evaluation = run.checkml_
```

The full ROBERT workflow creates the CheckML evaluation object automatically.
Standalone CheckML uses the same CSV roles: `csv_name` for evaluation and
`csv_test` for new prediction data.
