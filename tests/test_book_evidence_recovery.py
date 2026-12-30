from contextlib import nullcontext
from pathlib import Path
import json
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from book_background import VERSION, add_book_foundations, parse_book_review, project_book_pages, read, review_book
from learning_library import is_answer_appendix
from reading_foundations import candidate_passages
from background_explanation_precision import KEY, apply, complete_decision
from stable_qwen import fingerprint


class EvidenceRecoveryTests(unittest.TestCase):
    def test_shared_representative_and_source_list_page_are_shifted_once(self):
        source = dict(pdf_page=397, source="base", quote="Publisher evidence.")
        row = dict(source=source, sources=[source, dict(source, pdf_page=395)])
        book = dict(id="book", title="Book", offset=1557)
        projected = project_book_pages(row, book)
        self.assertEqual(projected["source"]["pdf_page"], 1954)
        self.assertEqual(projected["source"], projected["sources"][0])
        self.assertEqual(projected["sources"][0]["textbook"]["page"], 397)
        self.assertEqual(projected["sources"][1]["pdf_page"], 1952)
        self.assertEqual(row["source"]["pdf_page"], 397)

    def test_only_extra_closing_delimiters_can_be_removed(self):
        self.assertEqual(parse_book_review('```json\n{"reviews": []}}]\n```'), {"reviews": []})
        for raw in ['{"reviews": []} {"reviews": []}', '{"reviews": []} explanation', '{"reviews": [']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_book_review(raw)

    def test_unreadable_batch_keeps_verified_results_from_same_book(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            library = SimpleNamespace(books=root / "books")
            target = dict(id="target", quote="Friction slows a sled.", source_context="")
            requirements = [
                dict(id=str(i), target="target", intent="what", type="definition",
                     label="friction", question=f"Question {i}", anchor="Friction")
                for i in range(3)
            ]
            evidence = "Friction is a force that opposes relative motion between two surfaces."
            candidates = [dict(id="one", page=1, heading="Physics", text=evidence)]
            positive = dict(id="3", state="clear", relevance="background", answer="explicit",
                            type="definition", relation="defines", evidence=[dict(source="C1", sentences=[0])],
                            scope="general_principle", what="Friction is a kind of force.",
                            limit="This does not measure the effect.", bridge="This explains the force named in the sentence.",
                            answered_question="What friction means in this context.", target_span="Friction")
            def ask(folder, stage, prompt, payload, *args, **kwargs):
                if payload["questions"][0]["id"] == "1":
                    raise json.JSONDecodeError("Extra data", "", 0)
                return {"reviews": [positive]}, {"requests": 1}
            with patch("book_background.database_for_book"), patch(
                "reading_foundations.candidate_passages", return_value=candidates
            ), patch("reading_foundations.safe_call", side_effect=ask):
                value = review_book(root / "run", library, {"id": "book"}, [target], requirements)
            self.assertEqual(value["incomplete_questions"], 2)
            self.assertEqual(value["counts"]["confirmed"], 1)
            self.assertEqual(value["requirements"][2]["source"]["quote"], evidence)
            self.assertTrue(all(x["review_incomplete"] for x in value["requirements"][:2]))
            self.assertFalse(list((library.books / "book" / "background_reviews").glob("*.json")))

    def test_publisher_outline_filters_unlabelled_answer_key_before_candidate_quota(self):
        with TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "book.pdf"
            with fitz.open() as document:
                for _ in range(2):
                    document.new_page()
                document.set_toc([[1, "Body", 1], [1, "Appendix A Answers", 2]])
                document.save(pdf)
            rows = [
                dict(id="answer", page=2, heading="Body", text="A solution.", extra={"source":"publisher_table_cell"}),
                dict(id="body", page=1, heading="Body", text="A study passage."),
            ]
            with patch("prepared_background.rank_sources", return_value=rows), patch(
                "textbook_requirement_retrieval.connect", return_value=nullcontext(None)
            ), patch("textbook_requirement_retrieval.vocabulary_anchors", return_value=[]):
                candidates = candidate_passages(
                    "unused", {"terms": [], "label": "friction"}, {}, limit=1,
                    exclude_page=lambda page: is_answer_appendix(pdf, page),
                )
            self.assertEqual([row["id"] for row in candidates], ["body"])

    def test_saved_result_still_opens_after_inference_cache_policy_changes(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            report = run / "analysis/independent_background/report.json"
            report.parent.mkdir(parents=True)
            value = dict(version=VERSION, targets=[{"id":"saved"}], textbook_sha256="textbook",
                         prompt_key="a"*64)
            value["source_key"] = fingerprint(value["targets"])
            report.write_text(json.dumps(value))
            with patch("prepared_background.initial_targets",return_value=([],[])), patch(
                "prepared_background.saved_targets_match",return_value=True
            ), patch("book_background.digest",return_value="textbook"):
                self.assertEqual(read(run), value)

    def test_unmatched_precision_report_never_displays_an_unverified_new_row(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            report = run / "analysis/background_explanation_precision/report.json"
            report.parent.mkdir(parents=True)
            approved = dict(id="approved",status="confirmed",source={"quote":"Reviewed text."})
            pending = dict(approved,id="pending")
            edit = dict(evidence_key=fingerprint(approved),keep=True,reason="Grounded.",
                        target_span="target",explanation="explanation",bridge="bridge",limitation="limit",status="confirmed")
            report.write_text(json.dumps({"prompt_key":KEY,"reviews":[edit]}))
            valid, withheld = apply(run,[approved,pending],require_review=True)
            self.assertEqual(valid["status"],"confirmed")
            self.assertEqual(withheld["status"],"needs_review")
            self.assertTrue(withheld["scope_validation_pending"])

    def test_foundations_add_a_distinct_question_and_preserve_supported_base(self):
        base_row=dict(id="first",target="paper",question="What was measured?",
                      status="partial",intent="what",knowledge_type="property")
        supplement=dict(base_row,id="second",question="Why does it matter?",intent="why")
        unsupported=dict(base_row,id="third",question="Other?",status="needs_review")
        with patch("book_background.book_foundation_plan",return_value=([supplement],{"second": {}},[],False)), patch(
            "book_background.review_book",return_value={"requirements":[base_row,supplement,unsupported],
                                                        "incomplete_questions":0,"costs":[]}
        ):
            with TemporaryDirectory() as folder:
                merged=add_book_foundations(folder,None,{"id":"book"},[],{"requirements":[base_row]}, {})
        self.assertEqual([r["id"] for r in merged["requirements"]],["first","second"])
        self.assertEqual(merged["requirements"][1]["priority"],"foundation")

    def test_positive_precision_requires_exact_locator_index(self):
        job={"spans":["source-grounded phrase"]}
        positive=dict(keep=True,status="partial",reason="A valid reason.",explanation="A valid explanation.",
                      bridge="A valid connection.",limitation="A valid limitation.")
        self.assertFalse(complete_decision(job,positive))
        self.assertFalse(complete_decision(job,dict(positive,target_part=1)))
        self.assertTrue(complete_decision(job,dict(positive,target_part=0)))


    def test_a_general_explanation_does_not_color_a_superiority_claim(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            report = run / "analysis/background_explanation_precision/report.json"
            report.parent.mkdir(parents=True)
            row = dict(id="result",status="confirmed",source={"quote":"Textbook principle."})
            edit = dict(evidence_key=fingerprint(row),keep=True,reason="General principle.",
                        target_span="superior results",explanation="explanation",bridge="bridge",
                        limitation="limit",status="confirmed")
            report.write_text(json.dumps({"prompt_key":KEY,"reviews":[edit]}))
            displayed, = apply(run,[row],require_review=True)
            self.assertEqual(displayed["status"],"needs_review")
            self.assertIsNone(displayed["source"])
