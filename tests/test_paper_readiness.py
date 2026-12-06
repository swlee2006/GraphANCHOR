from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from background_requirements import units_from_D
from document_flow import (execute, read_flow, validate_summaries, validate_relations,
                           validate_edge_reviews, validate_groups, validate_group_ranges, SUMMARY_SYSTEM, SECTION_SYSTEM, RELATION_SYSTEM, GROUP_SYSTEM)
from paper_readiness import aggregate, coverage_for, inventory, snapshot


def fixture():
    def event(eid, pid, source, quote, kind):
        return dict(event_id=eid, proposition_id=pid, source=source, quote=quote, pdf_page=1,
                    predicate=dict(text="supports"), arguments=[dict(role="ARG0", text="Retrieval", concept_ids=["retrieval"])],
                    qualifiers=[], knowledge_types=[kind], heading_path=["Memory"], section_role="body")
    result = dict(events=[event("e0", "u0", "paper", "Retrieval supports remembering after a delay.", "observation"),
                          event("e1", "u1", "paper", "A recall task measures access to stored information.", "procedure"),
                          event("b0", "b", "base", "Retrieval makes stored information accessible.", "mechanism")], concepts=[])
    units = units_from_D(result)
    paragraphs = [dict(id="p" + str(i), unit_id="block" + str(i), section_id="s", pdf_page=1,
                       quote=units["u" + str(i)]["quote"], knowledge_ids=["u" + str(i)], extraction="analyzed", order=i) for i in range(2)]
    inv = dict(version="fixture", source_key="fixture-input", title="Synthetic test only", result=result,
               sections=[dict(id="s", title="Memory", paragraph_ids=["p0", "p1"])], paragraphs=paragraphs,
               units={k: u for k, u in units.items() if u["source"] == "paper"}, blank_pages=[], excluded_roles={})
    book = units["b"]
    coverage = dict(status="partial", covered=[dict(target_parts=[dict(i=1, text="Retrieval", role="ARG0", event_id="e0")],
        unit_id="b", background_event_ids=["b0"], function="explains_mechanism", scope="general_principle",
        explanation="Explains access to stored information.", limitation="Does not explain the delayed result.")],
        uncovered=[dict(target_parts=[dict(i=0, text=units["u0"]["quote"], role="assertion_relation", event_id="e0")],
                        explanation="The delayed result is not explained.", reason="not_in_candidates")])
    goal = dict(target=inv["units"]["u0"], coverage=coverage,
                questions=[dict(answers=[dict(unit=book, status="partial")])])
    return inv, dict(goals=[goal]), book


def ui_fixture():
    """Synthetic states for browser verification; never saved as research results."""
    inv, report, book = fixture()
    titles = ["학습과 기억의 기본 과정", "기억의 인출", "회상 과제의 측정 원리", "검사 시점에 따른 차이", "집단 간 비교 조건", "결론의 적용 범위"]
    for i in range(2, 6):
        p = deepcopy(inv["paragraphs"][0]);p.update(id="p" + str(i), unit_id="block" + str(i), order=i,
            section_id="s" + str(i // 2), quote="Synthetic source paragraph " + str(i) + ": retrieval supports memory after a delay.")
        if i < 4:
            u = deepcopy(inv["units"]["u0"]);u.update(id="u" + str(i), quote=p["quote"], event_ids=["e" + str(i)])
            inv["units"][u["id"]] = u;p["knowledge_ids"] = [u["id"]]
            g = deepcopy(report["goals"][0]);g["target"] = u
            if i == 2:
                g["coverage"]["uncovered"] = [];r = g["coverage"]["covered"][0]
                r.update(limitation="", target_parts=[dict(text=u["quote"], role="assertion_relation")])
            else:
                g["coverage"].update(status="unanswered", covered=[], uncovered=[dict(target_parts=[dict(text=u["quote"], role="assertion_relation")], reason="not_in_candidates", explanation="검토한 후보에서 설명을 확인하지 못했습니다.")])
            report["goals"].append(g)
        else:
            p.update(knowledge_ids=[], extraction="failed" if i == 4 else "pending")
        inv["paragraphs"].append(p)
    inv["sections"] = [dict(id="s" if i == 0 else "s" + str(i), title=label, paragraph_ids=["p" + str(2 * i), "p" + str(2 * i + 1)]) for i, label in enumerate(["개념적 배경", "연구 설계", "결과와 해석"])]
    flow = dict(paragraphs=[dict(id=p["id"], title=titles[i], summary="검증용 가상 내용입니다. 원문과 설명 범위를 함께 확인합니다.") for i, p in enumerate(inv["paragraphs"])],
                relations=[dict(id="r0", source="p0", target="p2", label="측정 원리", type="measures", explanation="측정 방법과 개념을 연결합니다.", evidence=[dict(paragraph_id="p0", quote=inv["paragraphs"][0]["quote"]), dict(paragraph_id="p2", quote=inv["paragraphs"][2]["quote"])]),
                           dict(id="r1", source="p2", target="p4", label="조건·한계", type="qualifies", explanation="비교 조건을 확인합니다.", evidence=[dict(paragraph_id="p2", quote=inv["paragraphs"][2]["quote"]), dict(paragraph_id="p4", quote=inv["paragraphs"][4]["quote"])])],
                edge_reviews={"r0": dict(status="covered", explanations=[dict(explanation="회상 과제의 측정 원리를 설명합니다.", quote=book["quote"], limitation="", unit=book)])})
    with patch("paper_readiness.inventory", return_value=inv), patch("shared_textbook_background.read_report", return_value=report), patch("document_flow.read_flow", return_value=(flow, "complete")):
        value = snapshot(Path("unused"))
    return dict(value, job=dict(status="complete"), llm_available=True, background_analysis=None)


class CoverageTests(unittest.TestCase):
    def test_partial_and_unreviewed_descendants_never_become_fully_blue(self):
        self.assertEqual(aggregate(["covered", "pending"]), "partial")
        self.assertEqual(aggregate(["covered", "failed"]), "partial")
        self.assertEqual(aggregate(["unconfirmed", "pending"]), "pending")
        self.assertEqual(aggregate(["unconfirmed", "unconfirmed"]), "unconfirmed")
        self.assertEqual(aggregate([]), "pending")

    def test_partly_explained_term_does_not_cover_the_result(self):
        inv, report, _ = fixture()
        value = coverage_for(inv["units"]["u0"], report["goals"][0])
        self.assertEqual(value["status"], "partial")
        self.assertTrue(value["covered"])
        self.assertTrue(value["uncovered"])

    def test_definition_only_cannot_cover_an_entire_assertion(self):
        inv, report, _ = fixture()
        goal = report["goals"][0]
        goal["coverage"]["uncovered"] = []
        row = goal["coverage"]["covered"][0]
        row.update(function="defines_term", limitation="")
        self.assertEqual(coverage_for(inv["units"]["u0"], goal)["status"], "partial")

    def test_whole_assertion_requires_reviewed_relation_and_no_remaining_parts(self):
        inv, report, _ = fixture()
        goal = report["goals"][0]
        goal["coverage"]["uncovered"] = []
        row = goal["coverage"]["covered"][0]
        row.update(limitation="", target_parts=[dict(text=inv["units"]["u0"]["quote"], role="assertion_relation")])
        self.assertEqual(coverage_for(inv["units"]["u0"], goal)["status"], "covered")
        row["scope"] = "different_scope"
        self.assertNotEqual(coverage_for(inv["units"]["u0"], goal)["status"], "covered")

    def test_mislabeled_explanatory_function_does_not_make_a_definition_explain_a_result(self):
        inv, report, _=fixture();goal=report['goals'][0];unit=inv['units']['u0']
        goal['coverage']['uncovered']=[];row=goal['coverage']['covered'][0]
        row.update(function='elaborates',limitation='',target_parts=[dict(text=unit['quote'],role='assertion_relation')])
        goal['questions'][0]['answers'][0]['unit']['frames'][0]['types']=['definition']
        self.assertEqual(coverage_for(unit,goal)['status'],'partial')
        row['function']='defines_term';unit['types']=['definition']
        self.assertEqual(coverage_for(unit,goal)['status'],'covered')

    def test_unassessed_and_foreign_text_remain_unknown(self):
        inv, report, _ = fixture()
        goal = report["goals"][0]
        goal["coverage"].update(status="unanswered", covered=[])
        goal["coverage"]["uncovered"][0]["reason"] = "not_assessed"
        self.assertEqual(coverage_for(inv["units"]["u0"], goal)["status"], "pending")
        goal["coverage"]["uncovered"][0]["target_parts"][0]["text"] = "foreign evidence"
        self.assertEqual(coverage_for(inv["units"]["u0"], goal)["status"], "pending")

    def test_snapshot_has_all_units_and_independent_analysis_counts(self):
        inv, report, _ = fixture()
        with patch("paper_readiness.inventory", return_value=inv), patch("shared_textbook_background.read_report", return_value=report), patch("document_flow.read_flow", return_value=({}, "not_generated")):
            value = snapshot(Path("unused"))
        self.assertEqual(value["analysis"]["knowledge_units"], 2)
        self.assertEqual(value["analysis"]["background_reviewed"], 1)
        self.assertEqual(value["sections"][0]["coverage_status"], "partial")
        self.assertEqual(len(value["paragraphs"]), 2)
        self.assertNotIn("readiness_score", value)

    def test_inventory_keeps_unselected_failed_and_empty_paragraphs(self):
        import fitz
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp);(run / "inputs").mkdir();(run / "analysis/events").mkdir(parents=True)
            (run / "analysis/propositions").mkdir();(run / "analysis/bundle").mkdir()
            with fitz.open() as doc:
                page = doc.new_page();page.insert_text((30, 40), "Synthetic fixture document.");doc.save(run / "inputs/paper.pdf")
            blocks = [dict(unit_id="block" + str(i), page_1_based=1, text="This is synthetic paragraph " + str(i), section_role="body", heading_path=["Methods"]) for i in range(3)]
            raw = [dict(proposition_id="raw" + str(i), unit_id="block" + str(i), source="paper") for i in range(2)]
            for path, value in [("propositions/propositions.json", raw), ("bundle/run_manifest.json", {}),
                                ("events/manifest.json", {}), ("events/audit.json", [dict(proposition_id="raw0", status="valid"), dict(proposition_id="raw1", status="schema_error")])]:
                (run / "analysis" / path).write_text(json.dumps(value))
            with patch("paper_readiness._structure", return_value=dict(title="Fixture", paragraphs=blocks, blank_pages=[])), patch("event_graph.read_events", return_value=dict(events=[], concepts=[], relations=[])):
                value = inventory(run)
            self.assertEqual([p["extraction"] for p in value["paragraphs"]], ["no_units", "failed", "pending"])
            self.assertEqual(len(value["sections"][0]["paragraph_ids"]), 3)


class FlowTests(unittest.TestCase):
    def test_range_grouping_binds_contiguous_source_ids_and_rejects_gaps(self):
        inv,_,_=fixture();rows=inv['paragraphs']
        value=dict(groups=[dict(start=0,end=1,title='앞부분',summary='첫 문단'),dict(start=1,end=2,title='뒷부분',summary='둘째 문단')])
        groups=validate_group_ranges(value,rows)
        self.assertEqual([p for g in groups for p in g['paragraph_ids']],['p0','p1'])
        value['groups'][1]['start']=0
        with self.assertRaises(ValueError):validate_group_ranges(value,rows)

    def test_saved_model_value_is_revalidated_before_any_new_request(self):
        inv,report,_=fixture();calls=[]
        with tempfile.TemporaryDirectory() as tmp,patch('paper_readiness.inventory',return_value=deepcopy(inv)),patch('shared_textbook_background.read_report',return_value=report):
            with patch('document_flow.validate_summaries',side_effect=ValueError('Previous validator rejected typography')):
                execute(Path(tmp),self.requester)
            def requester(*args):calls.append(args[0]);return self.requester(*args)
            recovered=execute(Path(tmp),requester)
            self.assertEqual(recovered['summarized'],2)
            self.assertNotIn(SUMMARY_SYSTEM,calls)

    def test_summary_unicode_ligature_is_bound_back_to_original_source(self):
        row=dict(id='p',quote='The ﬁnal test did not improve recall.',knowledge_ids=[])
        value=dict(paragraphs=[dict(id='p',title='결과',summary='검사 결과',knowledge_ids=[],evidence=['The final test did not improve recall.'])])
        projected=validate_summaries(value,[row])
        self.assertEqual(projected[0]['evidence'],[row['quote']])
        self.assertEqual(value['paragraphs'][0]['evidence'],['The final test did not improve recall.'])
        value['paragraphs'][0]['evidence']=['The final test did improve recall.']
        with self.assertRaises(ValueError):validate_summaries(value,[row])
        row['quote']="Students’ ﬁnal test\n\ndid not improve recall."
        value['paragraphs'][0]['evidence']=["Students' final test did not improve recall."]
        self.assertEqual(validate_summaries(value,[row])[0]['evidence'],[row['quote']])

    def test_bad_batch_retries_singletons_without_weakening_source_checks(self):
        inv,report,_=fixture()
        def requester(system,payload,model):
            if system==SUMMARY_SYSTEM and len(payload['paragraphs'])>1:
                raise ValueError('Malformed model JSON in batch')
            return self.requester(system,payload,model)
        with tempfile.TemporaryDirectory() as tmp,patch('paper_readiness.inventory',return_value=deepcopy(inv)),patch('shared_textbook_background.read_report',return_value=report):
            manifest=execute(Path(tmp),requester)
            self.assertEqual(manifest['summarized'],2)
            self.assertEqual(manifest['status'],'complete')
            self.assertTrue(list((Path(tmp)/'analysis/document_flow/failures').glob('*.json')))

    def requester(self, system, payload, model):
        if system == GROUP_SYSTEM:
            return dict(groups=[dict(title="논문 전체 흐름",summary="모든 문단의 조건을 보존한 내용 묶음",paragraph_ids=[p["id"] for p in payload["paragraphs"]])])
        if system in {SUMMARY_SYSTEM, SECTION_SYSTEM}:
            return dict(paragraphs=[dict(id=p["id"], title="원문에 근거한 내용", summary="조건을 보존한 내용 정리",
                knowledge_ids=p["knowledge_ids"], evidence=[p["quote"][:16]]) for p in payload["paragraphs"]])
        if system == RELATION_SYSTEM:
            return dict(relations=[dict(pair_id=p["id"], type="measures", direction="right_to_left",
                evidence_left=p["left"]["quote"], evidence_right=p["right"]["quote"], explanation="측정 방법을 연결합니다.") for p in payload["pairs"]])
        return dict(reviews=[dict(id=e["id"], status="partial", background_id=e["candidates"][0]["id"],
            function="explains_mechanism", quote=e["candidates"][0]["quote"], explanation="인출 과정의 배경 설명",
            limitation="지연 조건은 설명하지 않음") for e in payload["edges"]])

    def test_synthesis_cannot_omit_source_units_or_use_foreign_quotes(self):
        inv, _, _ = fixture();row = inv["paragraphs"][0]
        value = self.requester(SUMMARY_SYSTEM, dict(paragraphs=[row]), "fixture")
        self.assertEqual(len(validate_summaries(value, [row])), 1)
        value["paragraphs"][0]["knowledge_ids"] = []
        with self.assertRaises(ValueError): validate_summaries(value, [row])
        value["paragraphs"][0].update(knowledge_ids=row["knowledge_ids"], evidence=["invented quotation"])
        with self.assertRaises(ValueError): validate_summaries(value, [row])

    def test_relation_direction_and_both_source_quotes_are_checked(self):
        inv, _, _ = fixture();pair = dict(id="pair", left=inv["paragraphs"][0], right=inv["paragraphs"][1])
        value = self.requester(RELATION_SYSTEM, dict(pairs=[pair]), "fixture")
        edge = validate_relations(value, [pair])[0]
        self.assertEqual((edge["source"], edge["target"]), ("p1", "p0"))
        value["relations"][0]["evidence_left"] = "not in source"
        with self.assertRaises(ValueError): validate_relations(value, [pair])

    def test_none_decision_does_not_create_an_edge(self):
        inv, _, _ = fixture();pair = dict(id="pair", left=inv["paragraphs"][0], right=inv["paragraphs"][1])
        value = dict(relations=[dict(pair_id="pair", type="none", direction="none", evidence_left="", evidence_right="", explanation="")])
        self.assertEqual(validate_relations(value, [pair]), [])

    def test_content_grouping_cannot_drop_or_reorder_paper_content(self):
        inv, _, _ = fixture()
        value=self.requester(GROUP_SYSTEM,dict(paragraphs=inv['paragraphs']),"fixture")
        self.assertEqual(len(validate_groups(value,inv['paragraphs'])),1)
        value['groups'][0]['paragraph_ids'].reverse()
        with self.assertRaises(ValueError):validate_groups(value,inv['paragraphs'])

    def test_definition_cannot_paint_a_relation_blue(self):
        _, _, book = fixture();row = dict(id="edge", candidates=[dict(book, types=["definition"])])
        value = self.requester("edge", dict(edges=[row]), "fixture")
        with self.assertRaises(ValueError): validate_edge_reviews(value, [row])
        row["candidates"][0]["types"] = ["mechanism"]
        self.assertEqual(validate_edge_reviews(value, [row])["edge"]["status"], "partial")

    def test_all_paragraphs_resumable_requests_and_stale_source_rejection(self):
        inv, report, _ = fixture();calls = []
        def request(*args): calls.append(args[0]);return self.requester(*args)
        with tempfile.TemporaryDirectory() as tmp, patch("paper_readiness.inventory", return_value=deepcopy(inv)), patch("shared_textbook_background.read_report", return_value=report):
            run = Path(tmp);first = execute(run, request)
            self.assertEqual(first["status"], "complete")
            self.assertEqual(first["summarized"], 2)
            graph, status = read_flow(run, inv)
            self.assertEqual(status, "complete")
            self.assertEqual(len(graph["relations"]), 1)
            self.assertEqual(graph['groups'][0]['paragraph_ids'],['p0','p1'])
            self.assertEqual(graph["edge_reviews"][graph["relations"][0]["id"]]["status"], "partial")
            before = len(calls);execute(run, request)
            self.assertEqual(len(calls), before)
            self.assertEqual(read_flow(run, dict(inv, source_key="changed")), ({}, "stale"))
            changed = deepcopy(inv);changed["result"]["events"][-1]["quote"] += " changed textbook"
            self.assertEqual(read_flow(run, changed)[0]["edge_reviews"], {})

    def test_failure_is_partial_preserved_and_does_not_log_sdk_secrets(self):
        inv, _, _ = fixture()
        def fail(*args): raise RuntimeError("DO_NOT_WRITE_THIS_SECRET")
        with tempfile.TemporaryDirectory() as tmp, patch("paper_readiness.inventory", return_value=inv), patch("shared_textbook_background.read_report", return_value=None):
            manifest = execute(Path(tmp), fail)
            self.assertEqual(manifest["status"], "partial")
            self.assertEqual(manifest["summarized"], 0)
            for p in Path(tmp).rglob("*.json"):
                self.assertNotIn("DO_NOT_WRITE_THIS_SECRET", p.read_text())


if __name__ == "__main__":
    unittest.main()
