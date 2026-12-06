---
title: CheckML
emoji: 🩺
colorFrom: red
colorTo: indigo
sdk: gradio
sdk_version: 6.14.0
python_version: 3.12.12
app_file: app.py
suggested_hardware: cpu-basic
pinned: false
license: mit
short_description: Check the reliability and weaknesses of chemical ML models
---

![CheckML — Model Reliability Assessment](Logo_init.png)

[![GitHub Actions](https://img.shields.io/github/actions/workflow/status/TheAlegreGroup/checkml/deploy-huggingface.yml?branch=main&label=GitHub%20Actions&logo=githubactions)](https://github.com/TheAlegreGroup/checkml/actions/workflows/deploy-huggingface.yml)
[![Codecov](https://img.shields.io/codecov/c/github/TheAlegreGroup/checkml/main?label=Codecov&logo=codecov)](https://codecov.io/gh/TheAlegreGroup/checkml)
[![Read the Docs](https://img.shields.io/readthedocs/robert?label=Read%20the%20Docs&logo=readthedocs)](https://robert.readthedocs.io/en/latest/Report/score.html)
[![CheckML version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FTheAlegreGroup%2Fcheckml%2Fmain%2Fcheckml_versions.json&query=%24.versions%5B-1%3A%5D.id&label=CheckML&prefix=v&color=blue)](checkml_versions.json)

This repository contains the interface for the
[CheckML web server](https://huggingface.co/spaces/alegregroup/CheckML).

CheckML is a module of [ROBERT](https://github.com/TheAlegreGroup/robert).
Please submit changes to CheckML's core code, evaluation methods, and protocols
to the ROBERT repository.
