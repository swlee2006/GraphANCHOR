"""Real PDF structure/D materialization/flow storage with synthetic model responses."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from kg_bundle import write_json
from document_flow import SUMMARY_SYSTEM, SECTION_SYSTEM, RELATION_SYSTEM, GROUP_SYSTEM
from native_document_pipeline import pipeline as native_pipeline
def pipeline(args):
    with patch("execution_protocol.write_protocol",return_value={}),patch("execution_protocol.cache_allowed",return_value=False):return native_pipeline(args)
from paper_readiness import snapshot


class NativePipelineTests(unittest.TestCase):
    def fake_D(self, effort, limit, inputs, output, progress, **kwargs):
        import spacy
        from kg_native_qwen import adapt
        records = json.loads(Path(inputs).read_text());self.input_count = len(records)
        nlp = spacy.load("en_core_web_sm", disable=["ner"])
        folder = Path(output) / effort;folder.mkdir(parents=True)
        write_json(folder / "summary.json", {})
        write_json(folder / "protocol.json", {"synthetic_test_only": True,"model":"synthetic-validation-model"})
        for record in records:
            prediction = dict(events=[dict(predicate=[1, 2], participants=[dict(role="actor", span=[0, 1], event=None),
                dict(role="target", span=[2, 3], event=None)], qualifiers=[dict(kind="time", span=[3, 6])],
                types=["mechanism"], type_scopes=[dict(type="mechanism", status="resolved", about=[0], reference=[], outcome=[1])])],
                claims=[dict(events=[0], evidence=[0, len(record["tokens"])], focus=["Retrieval", "memory"])])
            write_json(folder / (record["id"] + ".response.json"), dict(status="valid", seconds=0, prediction=prediction))
            write_json(folder / (record["id"] + ".graph.json"), adapt(record, prediction, nlp))

    def fake_flow(self, system, payload, model):
        if system==GROUP_SYSTEM:
            return dict(groups=[dict(title="기억의 인출",summary="모든 원문 문단을 포함한 흐름",paragraph_ids=[p['id'] for p in payload['paragraphs']])])
        if system in {SUMMARY_SYSTEM, SECTION_SYSTEM}:
            return dict(paragraphs=[dict(id=p["id"], title="인출과 기억의 관계", summary="지연 조건을 포함하는 검증용 내용입니다.",
                knowledge_ids=p["knowledge_ids"], evidence=[p["quote"][:20]]) for p in payload["paragraphs"]])
        self.assertEqual(system, RELATION_SYSTEM)
        return dict(relations=[dict(pair_id=p["id"], type="none", direction="none", evidence_left="", evidence_right="", explanation="") for p in payload["pairs"]])

    def test_prepared_background_does_not_repeat_legacy_textbook_D_or_E(self):
        from native_document_pipeline import prepare_textbook
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'inputs').mkdir();(run/'inputs/textbook.pdf').write_bytes(b'fixture')
            stages=[]
            def stage(name,action):stages.append(name);return action()
            with patch('prepared_background.execute',return_value=dict(requests=0)),patch('shared_textbook_background.execute') as legacy,patch('shared_textbook_background.prepare_initial_map') as extra:
                prepare_textbook(run,stage,resume=True)
            self.assertEqual(stages,['prepared_background']);legacy.assert_not_called();extra.assert_not_called()

    def test_preparation_failure_keeps_old_analysis_available_and_marks_unassessed(self):
        from native_document_pipeline import prepare_textbook
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'inputs').mkdir();(run/'inputs/textbook.pdf').write_bytes(b'fixture')
            with patch('prepared_background.execute',side_effect=ValueError('unsupported catalog')),patch('shared_textbook_background.execute') as legacy,patch('shared_textbook_background.prepare_initial_map') as extra:
                prepare_textbook(run,lambda name,action:action())
            legacy.assert_not_called();extra.assert_not_called()
            status=json.loads((run/'analysis/prepared_background/unavailable.json').read_text())
            self.assertEqual(status['policy'],'background_unassessed_not_absent')

    def test_full_pdf_reaches_the_map_without_PURE_and_unreviewed_is_not_absence(self):
        import fitz
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp);(run / "inputs").mkdir()
            paper = run / "inputs/paper.pdf"
            with fitz.open() as doc:
                for i, timing in enumerate(("short", "long", "extended")):
                    page = doc.new_page();page.insert_text((45, 50), "Synthetic Memory Study", fontsize=20)
                    page.insert_textbox(fitz.Rect(45, 100, 550, 220),
                        f"Retrieval supports memory after {timing} delays in this synthetic example that is only used for automated testing of a full document.", fontsize=11)
                doc.save(paper)
            args = argparse.Namespace(output_dir=run / "analysis", paper=paper, textbook=None)
            with patch("kg_native_demo_build.infer", side_effect=self.fake_D), patch("document_flow._request", side_effect=self.fake_flow) as flow_request, patch("run_reading_questions.execute"), patch("paper_content_roles.execute",return_value={"requests":0}), patch("paper_claim_relations.execute",side_effect=ValueError("synthetic unavailable relationship")), contextlib.redirect_stdout(io.StringIO()):
                pipeline(args)
            flow_request.assert_not_called()
            peer_state=json.loads((run/"analysis/paper_claim_relations/unavailable.json").read_text())
            self.assertEqual(peer_state["policy"],"unreviewed_relationships_not_assumed_disconnected")
            value = snapshot(run)
            self.assertEqual(self.input_count, 3)
            self.assertEqual(value["analysis"]["paragraphs"], 3)
            self.assertEqual(value["analysis"]["summarized"], 0)
            self.assertFalse((run/"analysis/document_flow").exists())
            self.assertEqual(value["analysis"]["knowledge_units"], 3)
            self.assertEqual(value["analysis"]["background_reviewed"], 0)
            self.assertTrue(all(p["coverage_status"] == "pending" for p in value["paragraphs"]))
            self.assertEqual(value["relations"], [])
            self.assertEqual(json.loads((run / "analysis/pipeline_status.json").read_text())["status"], "complete")
            manifest=json.loads((run/'analysis/events/manifest.json').read_text())
            self.assertEqual(manifest['models']['model'],'synthetic-validation-model')


if __name__ == "__main__":
    unittest.main()
