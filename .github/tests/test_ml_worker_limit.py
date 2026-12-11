"""Public evaluations retain one ML worker across old and new backends."""
import ast
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class WorkerLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = ast.parse((ROOT / 'app.py').read_text(encoding='utf-8'))
        cls.runner = next(node.value.value for node in cls.application.body
                          if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == 'ROBERT_CAPTURE_RUNNER'
                                  for target in node.targets))
        tree = ast.parse(cls.runner)
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == '_limit_ml_workers')
        namespace = {'os': os, 'sys': sys}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<server worker policy>', 'exec'), namespace)
        cls.enforce = staticmethod(namespace['_limit_ml_workers'])

    def test_new_backend_cannot_request_more_workers(self):
        backend = SimpleNamespace(var_dict={'ml_workers': 4, 'seed': 17})
        with patch.dict(os.environ, {'ROBERT_MAX_ML_WORKERS': '64'}), patch.object(
                sys, 'argv', ['runner.py', '--ml_workers', '64']):
            self.enforce(backend)
            self.assertEqual(os.environ['ROBERT_MAX_ML_WORKERS'], '1')
            self.assertEqual(backend.var_dict['ml_workers'], 1)
            self.assertEqual(sys.argv[-2:], ['--ml_workers', '1'])
            self.assertEqual(backend.var_dict['seed'], 17)

    def test_legacy_backend_receives_no_unsupported_option(self):
        backend = SimpleNamespace(var_dict={'seed': 17})
        with patch.dict(os.environ, {'ROBERT_MAX_ML_WORKERS': '4'}), patch.object(sys, 'argv', ['runner.py']):
            self.enforce(backend)
            self.assertEqual(sys.argv, ['runner.py'])
            self.assertEqual(backend.var_dict, {'seed': 17})
            self.assertEqual(os.environ['ROBERT_MAX_ML_WORKERS'], '1')

    def test_limit_is_set_before_backend_import_and_in_launch_environment(self):
        bootstrap = self.runner.index('os.environ["ROBERT_MAX_ML_WORKERS"] = "1"')
        self.assertLess(bootstrap, self.runner.index('import numpy'))
        launch_limits = [value.value for node in ast.walk(self.application) if isinstance(node, ast.Dict)
                         for key, value in zip(node.keys, node.values)
                         if isinstance(key, ast.Constant) and key.value == 'ROBERT_MAX_ML_WORKERS'
                         and isinstance(value, ast.Constant)]
        self.assertEqual(launch_limits, ['1'])


if __name__ == '__main__':
    unittest.main()
