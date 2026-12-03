"""Keep Space, local setup, and CI runtime selection in agreement."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from runtime_config import RuntimeConfig, install_runtime, parse_runtime_config, read_runtime_config


CONFIG = '---\nsdk: gradio\nsdk_version: "5.1.2"\npython_version: 3.11.9\n---\n'


class RuntimeConfigTests(unittest.TestCase):
    def test_read_exact_versions_and_build_gradio_requirement(self):
        config = parse_runtime_config(CONFIG)
        self.assertEqual(config, RuntimeConfig("3.11.9", "5.1.2"))
        self.assertEqual(config.gradio_requirement, "gradio==5.1.2")

    def test_only_frontmatter_controls_versions(self):
        config = parse_runtime_config(CONFIG + "python_version: 9.9.9\n")
        self.assertEqual(config.python, "3.11.9")

    def test_yaml_comments_and_quotes(self):
        config = parse_runtime_config(CONFIG.replace("3.11.9", "'3.11.9' # runtime"))
        self.assertEqual(config.python, "3.11.9")

    def test_invalid_or_missing_settings_fail_before_installation(self):
        cases = [
            CONFIG.replace("sdk: gradio", "sdk: docker"),
            CONFIG.replace("3.11.9", "3.11"),
            CONFIG.replace("5.1.2", "latest"),
            CONFIG.replace("python_version: 3.11.9\n", ""),
            CONFIG.replace("python_version: 3.11.9", "python_version: 3.11.9\npython_version: 3.12.1"),
            CONFIG.rstrip("-\n"),
            "# Missing frontmatter\n" + CONFIG,
        ]
        for text in cases:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_runtime_config(text)

    def test_wrong_python_cannot_silently_install_a_different_runtime(self):
        with patch.object(sys, "version_info", (3, 10, 0)), patch("runtime_config.subprocess.run") as run:
            with self.assertRaises(RuntimeError):
                install_runtime(RuntimeConfig("3.11.9", "5.1.2"))
            run.assert_not_called()

    def test_installer_uses_the_configured_gradio_version(self):
        with patch.object(sys, "version_info", (3, 11, 9)), patch("runtime_config.importlib.util.find_spec", return_value=object()), patch(
            "runtime_config.subprocess.run"
        ) as run:
            install_runtime(parse_runtime_config(CONFIG))
            self.assertIn("gradio==5.1.2", run.call_args.args[0])

    def test_pip_bootstrapped_for_uv_created_environments(self):
        with patch.object(sys, "version_info", (3, 11, 9)), patch("runtime_config.importlib.util.find_spec", return_value=None), patch(
            "runtime_config.subprocess.run"
        ) as run:
            install_runtime(parse_runtime_config(CONFIG))
            self.assertIn("ensurepip", run.call_args_list[0].args[0])

    def test_requirements_do_not_duplicate_the_sdk_pin(self):
        read_runtime_config()
        for line in (ROOT / "requirements.txt").read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                self.assertFalse(line.lower().startswith("gradio"), "Gradio must be selected by README.md.")
