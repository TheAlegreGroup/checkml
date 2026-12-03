"""Exercise deployment failures without contacting the live Space."""

import hashlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_hf_deployment as verifier


class DeploymentVerificationTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"print('CheckML')\n"
        self.hashes = {"app.py": hashlib.sha256(self.payload).hexdigest()}
        self.info = {
            "sha": "hf-revision",
            "siblings": [
                {"rfilename": path}
                for path in ["app.py", ".checkml-deployment.json", ".gitattributes"]
            ],
            "runtime": {
                "stage": "RUNNING",
                "sha": "hf-revision",
                "domains": [{"domain": "example.hf.space", "stage": "READY"}],
            },
        }
        self.marker = {"commit": "github-commit", "repository": "TheAlegreGroup/checkml"}

    def verify(self, payload=None):
        responses = [self.info, self.marker, {"components": []}, self.info]
        with patch.object(verifier, "read_json", side_effect=responses), patch.object(
            verifier, "urlopen", return_value=io.BytesIO(self.payload if payload is None else payload)
        ):
            return verifier.verify_once(
                self.hashes, "github-commit", "TheAlegreGroup/checkml", "alegregroup/CheckML"
            )

    def test_correct_files_and_running_revision_pass(self):
        self.assertEqual(self.verify(), "hf-revision")

    def test_wrong_github_commit_cannot_pass(self):
        self.marker["commit"] = "older-commit"
        with self.assertRaises(verifier.Waiting):
            self.verify()

    def test_wrong_repository_cannot_pass(self):
        self.marker["repository"] = "another/repository"
        with self.assertRaises(verifier.VerificationFailed):
            self.verify()

    def test_old_app_still_running_cannot_pass(self):
        self.info["runtime"]["sha"] = "older-hf-revision"
        with self.assertRaises(verifier.Waiting):
            self.verify()

    def test_failed_build_cannot_pass(self):
        self.info["runtime"]["stage"] = "BUILD_ERROR"
        with self.assertRaises(verifier.VerificationFailed):
            self.verify()

    def test_modified_file_or_lfs_pointer_cannot_pass(self):
        for payload in [b"old application", b"version https://git-lfs.github.com/spec/v1\n"]:
            with self.subTest(payload=payload), self.assertRaises(verifier.VerificationFailed):
                self.verify(payload)

    def test_missing_file_cannot_pass(self):
        self.info["siblings"] = []
        with self.assertRaises(verifier.VerificationFailed):
            self.verify()

    def test_deleted_file_left_on_hub_cannot_pass(self):
        self.info["siblings"].append({"rfilename": "removed.py"})
        with self.assertRaises(verifier.VerificationFailed):
            self.verify()

    def test_git_metadata_excluded_but_application_assets_included(self):
        for path in [".github/workflows/deploy.yml", ".gitignore", "nested/.git/config"]:
            self.assertFalse(verifier.is_deployed_path(path))
        for path in ["app.py", "assets/linux.svg", "downloads/checkml.exe"]:
            self.assertTrue(verifier.is_deployed_path(path))

    def test_temporary_network_failure_is_retried(self):
        with patch.object(verifier, "verify_once", side_effect=[URLError("offline"), "ready"]), patch.object(
            verifier.time, "sleep"
        ):
            self.assertEqual(verifier.wait_for_deployment({}, "commit", "repo", "space", 60), "ready")

    def test_stale_deployment_eventually_fails(self):
        with patch.object(verifier, "verify_once", side_effect=verifier.Waiting("stale")), patch.object(
            verifier.time, "monotonic", side_effect=[0, 61]
        ), self.assertRaises(verifier.VerificationFailed):
            verifier.wait_for_deployment({}, "commit", "repo", "space", 60)


if __name__ == "__main__":
    unittest.main()
