import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fastapi.testclient import TestClient
from demo_api import create_app
from native_document_pipeline import pipeline as native_pipeline
def pipeline(args):
    with patch("execution_protocol.write_protocol",return_value={}),patch("execution_protocol.cache_allowed",return_value=False):return native_pipeline(args)


class ReadinessApiTests(unittest.TestCase):
    run_id = "d3052026-1111-4111-8111-000000000001"

    def test_live_external_demo_queue_is_not_reported_as_interrupted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'web_fixture';run=root/self.run_id;(run/'analysis').mkdir(parents=True)
            (run/'analysis/pipeline_status.json').write_text(json.dumps(dict(status='running',stage='document_flow')))
            (root.parent/'queue_status.json').write_text(json.dumps(dict(pid=os.getpid(),cases=[dict(run_id=self.run_id,status='analyzing')])))
            with TestClient(create_app(root)) as client:
                self.assertEqual(client.get('/api/runs/'+self.run_id).json()['status'],'running')

    def test_get_is_read_only_and_unknown_or_mismatched_runs_fail_honestly(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / self.run_id).mkdir()
            with TestClient(create_app(tmp)) as client, patch("paper_readiness.snapshot", return_value={"analysis": {}}) as project, patch("document_flow.execute") as infer:
                url = "/api/runs/" + self.run_id + "/paper-readiness"
                self.assertEqual(client.get(url).status_code, 200)
                self.assertEqual(client.get(url).status_code, 200)
                self.assertEqual(project.call_count, 2)
                infer.assert_not_called()
                self.assertEqual(client.get("/api/runs/not-a-uuid/paper-readiness").status_code, 404)
                project.side_effect = ValueError("SECRET_SDK_MESSAGE")
                response = client.get(url)
                self.assertEqual(response.status_code, 409)
                self.assertNotIn("SECRET_SDK_MESSAGE", response.text)

    def test_unconfigured_analysis_rejected_without_writing_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), TestClient(create_app(tmp, dict(proposition_provider="topdown", event_provider="qwen"))) as client:
            response = client.post("/api/runs", files={"paper": ("paper.pdf", b"%PDF-test")})
            self.assertEqual(response.status_code, 422)
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_upload_selects_native_path_and_does_not_queue_duplicate_D(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, OPENAI_BASE_URL="https://example.invalid", OPENAI_MODEL="fixture"), patch("demo_api.pipeline") as run:
            with TestClient(create_app(tmp, dict(proposition_provider="topdown", event_provider="qwen"))) as client:
                response = client.post("/api/runs", files={"paper": ("paper.pdf", b"%PDF-test")})
                self.assertEqual(response.status_code, 202)
                for _ in range(50):
                    if run.called:break
                    time.sleep(.01)
            options = run.call_args.args[0]
            self.assertTrue(options.native_document)
            self.assertFalse(options.defer_events)

    def test_explicit_post_runs_flow_once_and_preserves_safe_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, OPENAI_BASE_URL="https://example.invalid", OPENAI_MODEL="fixture"):
            folder = Path(tmp) / self.run_id;folder.mkdir()
            with patch("paper_readiness.inventory", return_value={}), patch("document_flow.execute", side_effect=RuntimeError("SECRET_SDK_MESSAGE")) as infer, TestClient(create_app(tmp)) as client:
                response = client.post("/api/runs/" + self.run_id + "/paper-readiness")
                self.assertEqual(response.status_code, 202)
                path = folder / "analysis/document_flow/progress.json"
                for _ in range(50):
                    if path.exists():break
                    time.sleep(.01)
            self.assertEqual(infer.call_count, 1)
            self.assertEqual(json.loads(path.read_text())["error_type"], "RuntimeError")
            self.assertNotIn("SECRET_SDK_MESSAGE", path.read_text())

    def test_native_bootstrap_requires_no_PURE_files_and_preserves_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp);(run / "inputs").mkdir();pdf = run / "inputs/paper.pdf";pdf.write_bytes(b"%PDF-original")
            job = run / "job.json";job.write_text('{"paper_name":"original.pdf"}')
            args = argparse.Namespace(output_dir=run / "analysis", paper=pdf, textbook=None)
            with patch("native_document_pipeline.analyze") as analyze:
                pipeline(args)
            analyze.assert_called_once()
            self.assertEqual(pdf.read_bytes(), b"%PDF-original")
            self.assertEqual(json.loads(job.read_text())["paper_name"], "original.pdf")
            manifest = json.loads((run / "analysis/bundle/run_manifest.json").read_text())
            self.assertEqual(manifest["execution_mode"], "fresh_PDF_native_D_not_PURE")
            self.assertEqual(manifest["inputs"]["base"]["status"], "not_provided")
            with self.assertRaises(ValueError):pipeline(args)

    def test_resume_verifies_source_before_using_previous_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'inputs').mkdir();pdf=run/'inputs/paper.pdf';pdf.write_bytes(b'%PDF-original')
            args=argparse.Namespace(output_dir=run/'analysis',paper=pdf,textbook=None)
            with patch('native_document_pipeline.analyze'):pipeline(args)
            args.resume=True
            with patch('native_document_pipeline.analyze') as analyze:pipeline(args)
            self.assertTrue(analyze.call_args.kwargs['resume'])
            pdf.write_bytes(b'%PDF-changed')
            with patch('native_document_pipeline.analyze') as analyze:
                with self.assertRaises(ValueError):pipeline(args)
                analyze.assert_not_called()

    def test_frontend_includes_integrated_support_assets(self):
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(tmp)) as client:
            page = client.get("/kg")
            self.assertIn("/assets/paper-readiness.js", page.text)
            for name in ("paper-readiness-map.js", "paper-readiness.js", "paper-readiness.css"):
                self.assertEqual(client.get("/assets/" + name).status_code, 200)


if __name__ == "__main__":
    unittest.main()
