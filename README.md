![](src/checkml/report/CheckML_logo.jpg)
# <p align="center"> CheckML</p>

[![CircleCI](https://dl.circleci.com/status-badge/img/gh/TheAlegreGroup/checkml/tree/main.svg?style=shield)](https://app.circleci.com/pipelines/github/TheAlegreGroup/checkml)
[![Read the Docs](https://img.shields.io/readthedocs/checkml?label=Read%20the%20Docs&logo=readthedocs)](https://checkml.readthedocs.io/)
[![PyPI](https://img.shields.io/pypi/v/checkml)](https://pypi.org/project/checkml/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## Documentation

Full documentation with installation instructions, technical details and examples can be found in [Read the Docs](https://checkml.readthedocs.io).

The online interface is available at [checkml.org](https://www.checkml.org).

## Recommended installation

For a pip installation in an environment with Python 3.14:

```shell
python -m pip install checkml
```

For the optional desktop interface, use `python -m pip install "checkml[desktop]"`.

Alternatively, download the [environment file](environment/env_checkml.yaml) and execute:

```shell
conda env create -f environment/env_checkml.yaml
```

## Terminal commands and Python API

See the [terminal guide](https://checkml.readthedocs.io/en/latest/CheckML/checkml_command_line.html) and
[CheckML Python guide](https://checkml.readthedocs.io/en/latest/CheckML/checkml_python.html).

## Update the program

Update to the latest version: `python -m pip install --upgrade checkml`.

## Developers and help desk

List of main developers and contact emails:

- [ ] [Juan V. Alegre-Requena](https://orcid.org/0000-0002-0769-7168). Contact: [jv.alegre@csic.es](mailto:jv.alegre@csic.es)
- [ ] [David Dalmau Ginesta](https://orcid.org/0000-0002-2506-6546). Contact: [ddalmau@unizar.es](mailto:ddalmau@unizar.es)

## License

CheckML is freely available under an [MIT](https://opensource.org/licenses/MIT) License.

## Acknowledgements

The program was a coordinated effort including insightful discussions with **Matthew Sigman** (University of Utah) and **Abigail Doyle** (UCLA).

We really THANK all the testers for their feedback and for participating in the reproducibility tests, including:

* **Jamie A. Cadge** (2026, University of Bath)
* **Wojtek Treyde** (2026, University of Oxford)
* **J. Pablo Martínez** (2026, University of Warsaw)
* **Daniel E. Trujillo-Gonzalez** (2026, University of Warsaw)
* **Rawan Alshehri** (2026, King Abdullah University of Science and Technology)
* **Ziyun Zhang** (2026, King Abdullah University of Science and Technology)
* **Lucía Morán-González** (2026, University of Oslo)
* **Alexandra P. Platt** (2026, Colorado State University)
* **Ruben Laplaza** (2026, IIQ-CSIC, Universidad de Sevilla)
* **Lukas M. Sigmund** (2026, AstraZeneca, Gothenburg)
* **Jules Schleinitz** (2026, California Institute of Technology)
* **Arslan Ahmad** (2026, Universitat de Girona)
* **Basile Parmelli** (2026, Chimie ParisTech, PSL University, CNRS)
* **Javier Alfonso-Ramos** (2026, Chimie ParisTech, PSL University, CNRS)
* **Albert Poater** (2026, Universitat de Girona)
* **Thijs Stuyver** (2026, Chimie ParisTech, PSL University, CNRS)
* **David Balcells** (2026, University of Oslo)
* **Anat Milo** (2026, Ben-Gurion University of the Negev)
* **Fernanda Duarte** (2026, University of Oxford)
* **Sarah E. Reisman** (2026, California Institute of Technology)
* **Robert S. Paton** (2026, Colorado State University)
* **Luigi Cavallo** (2026, King Abdullah University of Science and Technology)

## How to cite CheckML

Please, include these two citations that made the initiative possible:

* Dalmau, D.; Alegre Requena, J. V. ROBERT: Bridging the Gap between Machine Learning and Chemistry. *Wiley Interdiscip. Rev. Comput. Mol. Sci.* **2024**, *14*, e1733.
* CheckML publication coming soon
