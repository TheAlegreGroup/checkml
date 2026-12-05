"""External UI assets load independently and remain in the deployment bundle."""

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".github/scripts"))
import ui_assets
import verify_hf_deployment as verifier


class UIAssetTests(unittest.TestCase):
    def test_assets_load_from_another_working_directory_without_scientific_dependencies(self):
        code = (
            "import importlib.util, json, sys\n"
            f"spec = importlib.util.spec_from_file_location('ui_assets', {str(ROOT / 'ui_assets.py')!r})\n"
            "assets = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(assets)\n"
            "assert assets.CSS.strip()\n"
            "assert all(source.strip() for source in assets.SCRIPTS.values())\n"
            "assert not {'gradio', 'numpy', 'pandas', 'robert'} & set(sys.modules)\n"
            "print(json.dumps(sorted(assets.SCRIPTS)))\n"
        )
        with tempfile.TemporaryDirectory(prefix="checkml-assets-") as temporary:
            result = subprocess.run([sys.executable, "-I", "-c", code], cwd=temporary,
                                    capture_output=True, text=True, check=True, timeout=15)
        self.assertEqual(json.loads(result.stdout), sorted(ui_assets.SCRIPTS))

    def test_every_callback_is_registered_and_every_javascript_asset_is_used(self):
        tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
        referenced = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.keyword) or node.arg != "js":
                continue
            self.assertIsInstance(node.value, ast.Subscript, "Register browser callbacks in ui_assets.py")
            self.assertEqual(node.value.value.id, "SCRIPTS")
            referenced.add(ast.literal_eval(node.value.slice))
        self.assertEqual(referenced, set(ui_assets.SCRIPT_PATHS))
        self.assertEqual(set(ui_assets.SCRIPT_PATHS.values()), set(ui_assets.ASSET_ROOT.rglob("*.js")))

    def test_deployment_hashes_include_the_loader_stylesheet_and_nested_scripts(self):
        paths = {ROOT / "ui_assets.py", ui_assets.STYLESHEET_PATH, *ui_assets.SCRIPT_PATHS.values()}
        relative = {path.relative_to(ROOT).as_posix() for path in paths}
        for path in paths:
            self.assertTrue(path.is_file(), path)
        tracked = ("\0".join(sorted(relative)) + "\0").encode("utf-8")
        with patch.object(verifier.subprocess, "check_output", return_value=tracked):
            hashes = verifier.source_hashes(ROOT)
        self.assertEqual(set(hashes), relative)
        self.assertTrue(all(len(digest) == 64 for digest in hashes.values()))


if __name__ == "__main__":
    unittest.main()
