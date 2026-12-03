"""Read Python and Gradio pins from the Space's README configuration."""

import argparse
from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PIN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")


@dataclass(frozen=True)
class RuntimeConfig:
    python: str
    gradio: str

    @property
    def gradio_requirement(self):
        return f"gradio=={self.gradio}"


def parse_runtime_config(text: str) -> RuntimeConfig:
    """Read the three simple YAML scalars needed before installing dependencies."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("README.md must start with Hugging Face YAML configuration.")
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, separator, value = line.partition(":")
        if separator and key in {"sdk", "sdk_version", "python_version"}:
            if key in fields:
                raise ValueError(f"Duplicate runtime setting: {key}")
            tokens = shlex.split(value, comments=True)
            if len(tokens) != 1:
                raise ValueError(f"Expected a single scalar for {key}.")
            fields[key] = tokens[0]
    else:
        raise ValueError("README.md configuration has no closing --- delimiter.")
    if fields.get("sdk") != "gradio":
        raise ValueError("The Space SDK must be gradio.")
    for key in ("python_version", "sdk_version"):
        if not PIN.fullmatch(fields.get(key, "")):
            raise ValueError(f"{key} must pin an exact major.minor.patch version.")
    if tuple(map(int, fields["python_version"].split("."))) < (3, 10, 0):
        raise ValueError("The CheckML interface requires Python 3.10 or later.")
    return RuntimeConfig(fields["python_version"], fields["sdk_version"])


def read_runtime_config(readme: Path = ROOT / "README.md") -> RuntimeConfig:
    return parse_runtime_config(readme.read_text(encoding="utf-8"))


def install_runtime(config: RuntimeConfig):
    actual = ".".join(map(str, sys.version_info[:3]))
    if actual != config.python:
        raise RuntimeError(f"Use Python {config.python} from README.md; this interpreter is {actual}.")
    # uv-created virtual environments do not include pip by default.
    if importlib.util.find_spec("pip") is None:
        subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"], check=True)
    subprocess.run([
        sys.executable, "-m", "pip", "install", config.gradio_requirement,
        "-r", str(ROOT / "requirements.txt"),
    ], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--python-version", action="store_true")
    mode.add_argument("--gradio-requirement", action="store_true")
    mode.add_argument("--github-output", action="store_true")
    mode.add_argument("--install", action="store_true")
    args = parser.parse_args()
    config = read_runtime_config()
    if args.python_version:
        print(config.python)
    elif args.gradio_requirement:
        print(config.gradio_requirement)
    elif args.github_output:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            output.write(f"python-version={config.python}\n")
    elif args.install:
        install_runtime(config)
    else:
        print(json.dumps({"python": config.python, "gradio": config.gradio}))


if __name__ == "__main__":
    main()
