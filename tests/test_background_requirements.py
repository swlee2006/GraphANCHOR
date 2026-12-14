import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import background_requirements as bg


def event(eid,pid,source,quote,parent=None):
    return dict(event_id=eid,proposition_id=pid,source=source,quote=quote,pdf_page=1,parent_proposition_id=parent or pid,
        predicate=dict(text="retrieval",start=0,end=9),arguments=[dict(role="ARG0",text="memory retrieval",concept_ids=[source+"_c"],start=0,end=16)],
        knowledge_types=["mechanism"],display_eligible=True,reporting_event=False,diagnostics=[])


class BackgroundTests(unittest.TestCase):
    def test_requirement_search_types_prioritize_but_do_not_create_explanation(self):
        def unit(id,text,types):return dict(id=id,quote=text,types=types,frames=[])
        pool=[unit('definition','Memory retrieval is accessing stored information.',['definition']),
            unit('mechanism','Memory retrieval activates stored memory associations.',['mechanism']),
            unit('irrelevant','Covalent bonds share electrons.',['mechanism'])]
        definitions=bg.rank_requirement_candidates(pool,'memory retrieval','term_meaning')
        mechanisms=bg.rank_requirement_candidates(pool,'memory retrieval','mechanism')
        self.assertEqual(definitions[0]['unit']['id'],'definition')
        self.assertEqual(mechanisms[0]['unit']['id'],'mechanism')
        self.assertNotIn('irrelevant',{c['unit']['id'] for c in mechanisms})
        self.assertTrue(all(c['status']=='retrieval_candidate_not_explanation' for c in mechanisms))

    def test_foundational_query_can_find_missing_paper_terminology_without_old_priority(self):
        pool=[dict(id='new',quote='Complementary bases pair through hydrogen bonds.',types=['mechanism'],frames=[]),
              dict(id='prior',quote='Cas9 is a protein.',types=['definition'],frames=[])]
        ranked=bg.rank_requirement_candidates(pool,'Cas9 cleavage','mechanism',
            dict(query='How do complementary bases pair?',concepts=['complementary bases','hydrogen bonds']))
        self.assertEqual(ranked[0]['unit']['id'],'new')

    def data(self):
        events=[event("p","target","paper","Memory retrieval improves memory retention.","abstract"),
            event("s","sibling","paper","Memory retrieval improves memory retention.","abstract"),
            event("n","neighbor","paper","Memory retrieval retrieves information from memory storage.","introduction"),
            event("b","background","base","Memory retrieval brings information from memory storage.")]
        return dict(events=events,concepts=[dict(concept_id=s+"_c",label="memory",sources=[s]) for s in ("base","paper")],relations=[])

    def plan(self,result):
        with patch.object(bg,"project_concepts",return_value=dict(claims=[dict(number=1,event_id="p",proposition_id="target")])):
            return bg.make_plan(result,{})

    def test_requires_d_types_but_not_shared_dictionary_ids(self):
        plan=self.plan(self.data());goal=plan["goals"][0]
        self.assertEqual([n["category"] for n in goal["requirements"]],["term_meaning","mechanism"])
        for need in goal["requirements"]:
            self.assertEqual({c["unit"]["source"] for c in need["candidates"]},{"base","paper"})
            self.assertNotIn("sibling",{c["unit"]["id"] for c in need["candidates"]})
        payload=json.loads(bg.messages(goal)[1]["content"])
        self.assertTrue(payload["requirements"][0]["candidates"][0]["id"].startswith("answer_"))

    def test_unknown_types_do_not_invent_necessary_knowledge(self):
        data=self.data();data["events"][0]["knowledge_types"]=[]
        self.assertEqual(self.plan(data)["goals"][0]["requirements"],[])

    def test_ungrounded_evidence_and_duplicate_rows_rejected(self):
        goal=self.plan(self.data())["goals"][0]
        rows=[dict(id=c["id"],relation="partial_background",evidence_target="Memory retrieval",evidence_candidate="Memory retrieval",
            explanation="정의의 일부",limitation="필요성 미검증") for n in goal["requirements"] for c in n["candidates"]]
        self.assertEqual(len(bg.validate(dict(assessments=rows),goal)),len(rows))
        rows[0]["evidence_candidate"]="invented scientific statement"
        with self.assertRaises(ValueError):bg.validate(dict(assessments=rows),goal)

    def test_failed_review_is_not_coverage(self):
        with tempfile.TemporaryDirectory() as folder:
            report=bg.report_for(self.plan(self.data()),folder)
            self.assertTrue(all(n["coverage_status"]=="not_established_in_analyzed_scope" for n in report["goals"][0]["requirements"]))
            self.assertFalse(any(n["review_complete"] for n in report["goals"][0]["requirements"]))

    def test_one_bad_quote_does_not_validate_it_or_discard_other_items(self):
        goal=self.plan(self.data())["goals"][0]
        rows=[dict(id=c["id"],relation="partial_background",evidence_target="Memory retrieval",evidence_candidate="Memory retrieval",
            explanation="원리 일부",limitation="일부만 설명") for n in goal["requirements"] for c in n["candidates"]]
        rows[0]["evidence_candidate"]="fabricated evidence"
        valid,errors=bg.validate_rows(dict(assessments=rows),goal)
        self.assertEqual(len(valid),len(rows)-1)
        self.assertEqual(errors[0]["id"],rows[0]["id"])

    def test_only_reviewed_explanations_change_graph_and_paper_source_preserved(self):
        data=self.data();report=self.plan(data)
        for need in report["goals"][0]["requirements"]:
            for c in need["candidates"]:
                c["review"]=dict(relation="scope_mismatch" if c["unit"]["source"]=="base" else "partial_background")
        claim=dict(proposition_id="target",event_id="p",member_event_ids=["p"],paths=[])
        view=dict(claims=[claim],events=[data["events"][0]],paths=[],gap_count=1)
        with patch.object(bg,"project_groups",side_effect=lambda result,selected,claims,paths:dict(events=list(selected.values()),claims=claims,paths=paths,edges=[])):
            actual=bg.attach(view,data,report)
        self.assertEqual({e["event_id"] for e in actual["events"]},{"p","n"})
        self.assertEqual(actual["paths"][0]["background_source"],"paper")

    def test_result_restatement_cannot_serve_as_definition_or_mechanism_by_label_alone(self):
        candidate=dict(unit=dict(types=["observation"]),review=dict(relation="direct_explanation"))
        self.assertFalse(bg.is_explanation(candidate,"term_meaning"))
        self.assertFalse(bg.is_explanation(candidate,"mechanism"))


if __name__=="__main__":unittest.main()
