"""Static export invariants on synthetic frames; not a semantic accuracy measurement."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from background_claim_relations import VERSION
from static_export import freeze
from test_result_last_projection import data, event


def case():
    events = [event("p" + str(i), "paper") for i in range(3)]
    events.append(dict(event("b0", "base", left="rna", right="protein"), knowledge_types=["definition"]))
    ranking = dict(method="reviewed", sources=dict(paper=[
        dict(proposition_id=e["proposition_id"], content_role=dict(primary="result")) for e in events[:3]]))
    review = dict(version=VERSION, links=[dict(
        id="l1", paper_id="p0", role="explanatory", question_id="q1", paper_event_id="p0",
        relation=dict(paper_event_ids=["p0"], background_event_ids=["b0"], function="defines_term",
                      direction="background_to_paper"),
        background=dict(quote="RNA is a molecule."))])
    return data(events), ranking, review


class StaticExportTests(unittest.TestCase):
    def test_background_is_marked_not_dropped(self):
        result, ranking, review = case()
        graph = freeze(result, ranking, None, review)
        layers = {n["id"]: n["layer"] for n in graph["nodes"]}
        self.assertEqual(layers["p0"], "core")
        self.assertEqual(layers["b0"], "background")
        self.assertEqual(layers["protein"], "background")
        self.assertEqual(len(graph["background_paths"]), 1)

    def test_core_sentences_are_numbered_on_nodes(self):
        result, ranking, review = case()
        graph = freeze(result, ranking, None, review)
        numbered = {n["id"]: n["claim_number"] for n in graph["nodes"] if "claim_number" in n}
        self.assertEqual(numbered, {c["event_id"]: c["number"] for c in graph["claims"]})

    def test_every_edge_endpoint_exists_and_output_is_json(self):
        result, ranking, review = case()
        graph = json.loads(json.dumps(freeze(result, ranking, None, review)))
        ids = {n["id"] for n in graph["nodes"]}
        self.assertTrue(all(e["source"] in ids and e["target"] in ids for e in graph["edges"]))
        self.assertTrue(all(e["layer"] in {"core", "background"} for e in graph["edges"]))

    def test_no_review_keeps_only_core(self):
        result, ranking, _ = case()
        graph = freeze(result, ranking)
        self.assertEqual({n["layer"] for n in graph["nodes"]}, {"core"})

    def test_current_preparation_exports_only_source_bound_reviewed_evidence(self):
        result, ranking, review = case()
        claim = freeze(result, ranking, None, review)["claims"][0]
        row = dict(target=claim["proposition_id"], anchor=claim["quote"], status="partial",
                   graph_spans=[claim["quote"], "not in the paper"], question="What is the relevant background?",
                   source=dict(quote="A verified textbook excerpt.", pdf_page=12))
        skipped = [dict(row, status="needs_review"), dict(row, anchor="wrong source"),
                   dict(row, not_for_preparation=True)]
        graph = freeze(result, ranking, None, review, prepared=[row, *skipped])
        evidence, = graph["textbook_evidence"][claim["event_id"]]
        self.assertEqual(evidence["spans"], [claim["quote"]])
        self.assertEqual(evidence["sources"][0]["page"], 12)


if __name__ == "__main__":
    unittest.main()
