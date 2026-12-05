"""Result metadata must not rasterize images; only registered assets may render."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
from preview_assets import PreviewAssets, PreviewUnavailable


def identifiers(url):
    token, filename = url.split("/")[-2:]
    return token, filename.removesuffix(".png")


class PreviewAssetTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="checkml-previews-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.assets = PreviewAssets(self.root, 3600)
        self.addCleanup(self.assets.clear_cache)

    def report(self, pages=3):
        path = self.root / "report.pdf"
        with app.fitz.open() as document:
            for index in range(pages):
                document.new_page().insert_text((50, 50), f"Page {index + 1}")
            document.save(path)
        return path

    def test_registering_thousands_of_structures_does_not_parse_or_draw_molecules(self):
        from rdkit import Chem
        with patch.object(Chem, "MolFromSmiles", side_effect=AssertionError("must stay lazy")):
            urls = self.assets.molecules([f"[CH3:{n + 1}]CO" for n in range(10_000)])
        self.assertEqual(len(urls), 10_000)
        self.assertEqual(len(list(self.root.rglob("manifest.json"))), 1)
        self.assertEqual(list(self.root.rglob("*.png")), [])

    def test_structure_is_rendered_once_and_concurrent_requests_reuse_the_cache(self):
        url = self.assets.molecules(["CCO", " CCO ", "", "CCN"])["CCO"]
        with patch.object(self.assets, "_draw", wraps=self.assets._draw) as draw:
            with ThreadPoolExecutor(max_workers=6) as pool:
                images = list(pool.map(lambda _: self.assets.render(*identifiers(url)), range(6)))
            self.assertEqual(draw.call_count, 1)
        self.assertTrue(images[0].startswith(b"\x89PNG"))
        self.assertTrue(all(image == images[0] for image in images))
        self.assertEqual(len(list(self.root.rglob("*.png"))), 1)

    def test_invalid_structures_are_cached_as_unavailable_without_affecting_other_assets(self):
        urls = self.assets.molecules(["not_a_valid_smiles", "CCO", "C" * 8193])
        self.assertNotIn("C" * 8193, urls)
        with patch.object(self.assets, "_draw", wraps=self.assets._draw) as draw:
            for _ in range(2):
                with self.assertRaises(PreviewUnavailable):
                    self.assets.render(*identifiers(urls["not_a_valid_smiles"]))
            self.assertEqual(draw.call_count, 1)
        self.assertTrue(self.assets.render(*identifiers(urls["CCO"])).startswith(b"\x89PNG"))

    def test_pdf_metadata_is_lazy_capped_and_reopening_reuses_page_urls(self):
        source = self.report(45)
        with patch.object(app.fitz.Page, "get_pixmap", side_effect=AssertionError("must stay lazy")):
            pages, total = self.assets.pdf_pages(source, 40)
        self.assertEqual((len(pages), total), (40, 45))
        self.assertEqual(list(self.root.rglob("*.png")), [])
        self.assertEqual(self.assets.pdf_pages(source, 40)[0], pages)
        self.assets.render(*identifiers(pages[4]["url"]))
        self.assertEqual(len(list(self.root.rglob("*.png"))), 1)
        self.assertGreater(pages[0]["height"], 0)

    def test_unknown_tokens_paths_and_assets_from_other_runs_are_rejected(self):
        first = identifiers(self.assets.molecules(["CCO"])["CCO"])
        second = identifiers(self.assets.molecules(["CCN"])["CCN"])
        for token, key in [("../outside", first[1]), (first[0], "../outside"), ("0" * 32, first[1]), (first[0], second[1])]:
            with self.subTest(token=token), self.assertRaises(PreviewUnavailable):
                self.assets.render(token, key)
        outside = self.root.parent / "outside.pdf"
        with self.assertRaises(PreviewUnavailable):
            self.assets.pdf_pages(outside, 40)

    def test_expired_or_changed_sources_cannot_be_rendered_or_extended_by_requests(self):
        source = self.report()
        pages, _ = self.assets.pdf_pages(source, 40)
        token, key = identifiers(pages[0]["url"])
        directory = self.root / ("preview_" + token)
        before = directory.stat().st_mtime
        self.assets.render(token, key)
        self.assertAlmostEqual(directory.stat().st_mtime, before, places=5)
        with patch("preview_assets.time.time", return_value=before + 3601):
            with self.assertRaises(PreviewUnavailable):
                self.assets.render(token, key)
            with self.assertRaises(PreviewUnavailable):
                self.assets.pdf_pages(source, 40)
        source.write_bytes(source.read_bytes() + b"\n")
        with self.assertRaises(PreviewUnavailable):
            self.assets.render(token, key)

    def test_http_endpoint_uses_gradio_authentication_and_registered_urls_only(self):
        from gradio.routes import App
        url = self.assets.molecules(["CCO"])["CCO"]
        with app.gr.Blocks() as blocks:
            app.gr.HTML("Private test")
        blocks.auth = [("tester", "password")]
        blocks.blocked_paths = [str(self.root)]
        server = App.create_app(blocks, app_kwargs={"routes": self.assets.routes()})
        with TestClient(server) as client:
            with patch.object(self.assets, "render", wraps=self.assets.render) as render:
                self.assertEqual(client.get(url).status_code, 401)
                render.assert_not_called()
            self.assertEqual(client.post("/login", data={"username": "tester", "password": "password"}).status_code, 200)
            self.assertEqual(client.get("/gradio_api/login_check").status_code, 200)
            response = client.get(url)
            self.assertEqual(response.status_code, 200, response.text[:200])
            self.assertEqual(response.headers["content-type"], "image/png")
            self.assertIn("private", response.headers["cache-control"])
            manifest = self.root / ("preview_" + identifiers(url)[0]) / "manifest.json"
            self.assertEqual(client.get("/gradio_api/file=" + manifest.as_posix()).status_code, 403)
            self.assertEqual(client.get("/checkml-preview/unknown/unknown.png").status_code, 404)

    def test_prediction_metadata_and_pdf_markup_do_not_draw_assets(self):
        directory = self.root / "run"
        (directory / "PREDICT").mkdir(parents=True)
        data = pd.DataFrame({"Name": ["a", "b"], "y": [1., 2.], "y_pred": [1.1, 2.1], "SMILES": ["CCO", "CCN"]})
        data.to_csv(directory / "PREDICT" / "model.csv", index=False)
        with patch.object(app, "PREVIEW_ASSETS", self.assets), patch.object(self.assets, "_draw", side_effect=AssertionError("must stay lazy")):
            store = app._prediction_store(directory, "y", "Name", "SMILES", "Regression", data, None)
            markup = app._report_preview_html([str(self.report())])
        self.assertTrue(store["tables"]["PREDICT/model"][0]["__structure_url"].startswith("/checkml-preview/"))
        self.assertNotIn("__smiles", store["tables"]["PREDICT/model"][0])
        self.assertIn("data-preview-src=", markup)
        self.assertNotIn('<img src=', markup)
        self.assertEqual(list(self.root.rglob("*.png")), [])

    def test_native_auth_dependency_is_required_for_preview_requests_too(self):
        from gradio.routes import App
        url = self.assets.molecules(["CCO"])["CCO"]
        with app.gr.Blocks() as blocks:
            app.gr.HTML("Dependency authentication")
        server = App.create_app(
            blocks, app_kwargs={"routes": self.assets.routes()},
            auth_dependency=lambda request: request.headers.get("X-Test-User"),
        )
        with TestClient(server) as client:
            self.assertEqual(client.get(url).status_code, 401)
            self.assertEqual(client.get(url, headers={"X-Test-User": "tester"}).status_code, 200)

    def test_unavailable_preview_cache_does_not_discard_prediction_results(self):
        directory = self.root / "run"
        (directory / "PREDICT").mkdir(parents=True)
        data = pd.DataFrame({"Name": ["a"], "y": [1.], "y_pred": [1.1], "SMILES": ["CCO"]})
        data.to_csv(directory / "PREDICT" / "model.csv", index=False)
        with patch.object(app.PREVIEW_ASSETS, "molecules", side_effect=OSError("Cache unavailable")):
            store = app._prediction_store(directory, "y", "Name", "SMILES", "Regression", data, None)
        point = store["tables"]["PREDICT/model"][0]
        self.assertEqual((point["__actual"], point["__predicted"]), (1., 1.1))
        self.assertEqual(point["__structure_url"], "")

    def test_unusual_pdf_page_sizes_have_bounded_raster_dimensions(self):
        rect = app.fitz.Rect(0, 0, 50_000, 50_000)
        scale = self.assets._scale(rect)
        self.assertLessEqual(max(rect.width, rect.height) * scale, 1800)
        self.assertLessEqual(rect.width * rect.height * scale * scale, 2_000_001)

    def test_deselecting_the_pdf_tab_does_not_prepare_hidden_html(self):
        selected = app.gr.SelectData(None, {"index": 1, "value": "PDF report", "selected": True})
        deselected = app.gr.SelectData(None, {"index": 1, "value": "PDF report", "selected": False})
        self.assertEqual(app.select_pdf_preview("request", selected), "request")
        self.assertEqual(app.select_pdf_preview("request", deselected), app.gr.skip())

    def test_late_pdf_markup_cannot_restore_an_old_report_after_inputs_change(self):
        state = app.EvaluationResultsState()
        revision = state.begin()
        store = {"_revision": revision, "_report_paths": ["report.pdf"]}
        def finish(_paths):
            state.invalidate()
            return "obsolete report"
        with patch.object(app, "_report_preview_html", side_effect=finish):
            self.assertEqual(app.load_report_preview(store, state), app.gr.skip())
        with patch.object(app, "_report_preview_html") as render:
            self.assertEqual(app.load_report_preview(store, state), app.gr.skip())
            render.assert_not_called()


if __name__ == "__main__":
    unittest.main()
