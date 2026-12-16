import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from book_background import plan_questions, review_book
from prompt_store import structured_prompt


class ConsolidatedBookPrompts(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.run = root / "run"
        self.library = SimpleNamespace(root=root / "library", books=root / "library" / "books")
        self.examples = json.loads((Path(__file__).resolve().parents[1] / "examples/prompt-few-shot.json").read_text())["examples"]
        example = self.examples[0]["input"]["targets"][0]
        self.target = dict(id="target", quote=example["quote"], event_id="event", source_context=example["source_context"], frames=[])

    def test_question_batch_no_separate_hypothesis_call(self):
        with patch("reading_foundations.safe_call", return_value=(self.examples[0]["expected_output"], {"requests": 1})) as request:
            rows, _, _ = plan_questions(self.run, [self.target], self.library)
        self.assertEqual(rows[0]["target"], "target")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[2], structured_prompt("paper_needs"))

    def test_positive_candidate_does_not_trigger_redundant_book_audit(self):
        example = self.examples[1]
        row = example["input"]["questions"][0]["candidates"][0]
        candidate = dict(id="median", page=1, heading=row["heading"], text=row["sentences"][0]["text"])
        question = dict(self.examples[0]["expected_output"]["requirements"][0], id="question", target="target")
        book = dict(id="book")
        with patch("book_background.database_for_book"), patch("reading_foundations.candidate_passages", return_value=[candidate]), patch(
            "reading_foundations.safe_call", return_value=(example["expected_output"], {"requests": 1})
        ) as request:
            report = review_book(self.run, self.library, book, [self.target], [question])
        self.assertEqual(report["requirements"][0]["status"], "confirmed")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[2], structured_prompt("book_evidence"))

    def test_invalid_anchor_retries_only_the_unresolved_target(self):
        example = self.examples[0]["expected_output"]["requirements"][0]
        other = dict(self.target, id="other", event_id="event2", quote="Friction slows a sled.")
        bad = dict(example, target="2", anchor="median trip duration")
        repaired = dict(example, target="2", anchor="Friction", label="friction",
                        question="마찰이 물체의 운동을 방해하는 이유는 무엇인가요?", terms=["friction force"])
        replies = [
            (dict(requirements=[example, bad]), {"requests": 1}),
            (dict(requirements=[repaired]), {"requests": 1}),
        ]
        with patch("reading_foundations.safe_call", side_effect=replies) as request:
            rows, _, _ = plan_questions(self.run, [self.target, other], self.library)
        self.assertEqual([row["target"] for row in rows], ["target", "other"])
        retry_payload = request.call_args_list[1].args[3]
        self.assertEqual([target["id"] for target in retry_payload["targets"]], ["2"])

    def test_invalid_anchor_does_not_remove_other_questions_or_cache_partial_plan(self):
        example = self.examples[0]["expected_output"]["requirements"][0]
        other = dict(self.target, id="other", event_id="event2", quote="Friction slows a sled.")
        bad = dict(example, target="2", anchor="median trip duration")
        replies = [
            (dict(requirements=[example, bad]), {"requests": 1}),
            (dict(requirements=[bad]), {"requests": 1}),
        ]
        with patch("reading_foundations.safe_call", side_effect=replies):
            rows, _, _ = plan_questions(self.run, [self.target, other], self.library)
        self.assertEqual([row["target"] for row in rows], ["target"])
        path = self.run / "analysis/independent_background/plan/incomplete.json"
        self.assertEqual(json.loads(path.read_text())["target_ids"], ["other"])
        self.assertEqual(list((self.library.root / "paper_plans").glob("*.json")), [])

    def test_process_can_propose_only_partial_evidence_for_a_why_question(self):
        example = self.examples[1]
        candidate = example["input"]["questions"][0]["candidates"][0]
        job = dict(id="1", target=self.target,
                   requirement=dict(self.examples[0]["expected_output"]["requirements"][0], id="question"),
                   candidates={"C1":dict(id="passage",page=1,heading=candidate["heading"],
                                         sentences=[sentence["text"] for sentence in candidate["sentences"]])})
        positive = dict(example["expected_output"]["reviews"][0],relation="explains_process")
        from reading_foundations import validate_answers
        rows, errors = validate_answers({"reviews":[positive]},[job],"book")
        self.assertFalse(errors)
        self.assertEqual(rows["1"]["status"],"partial")
        self.assertEqual(rows["1"]["scope"],"general_principle")
