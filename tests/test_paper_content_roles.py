"""Role diversity, source validation and shared PDF/map selection invariants."""
import json
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from paper_content_roles import validate,balance,read_roles,candidate_rows,PROMPT_KEY,ROLES,SELECTION_KEY,validate_selection
from proposition_highlights import rank_for_views
from stable_qwen import fingerprint
from kg_bundle import digest

class ContentRoleTests(unittest.TestCase):
    def rows(self):
        return [dict(id=str(i),quote=text,section_role='body',pdf_page=1) for i,text in enumerate(['Memory stores experiences over time.','We compared testing with repeated study after one week.','We introduce a new experimental memory paradigm.','Delayed testing improved recall by twenty percent.','Retrieval therefore supports durable retention.','The sample was limited to university students.'])]

    def annotations(self):
        return dict(sentences=[dict(id=r['id'],primary=role,roles=[role],importance=3,evidence=r['quote'][:25]) for r,role in zip(self.rows(),ROLES)])

    def test_exact_evidence_ids_and_complete_roles_required(self):
        rows=self.rows();valid=validate(self.annotations(),rows);self.assertEqual(len(valid),6)
        v=self.annotations();v['sentences'][0]['evidence']='invented text'
        self.assertEqual(validate(v,rows)['0']['evidence'],rows[0]['quote'])
        for field,value in [('primary','novelty_score'),('importance',True),('id','foreign')]:
            v=self.annotations();v['sentences'][0][field]=value
            with self.assertRaises(ValueError):validate(v,rows)
        v=self.annotations();v['sentences'].pop()
        with self.assertRaises(ValueError):validate(v,rows)

    def test_balancing_includes_body_methods_and_results_not_abstract_repeats(self):
        labels=validate(self.annotations(),self.rows())
        ranked=[dict(proposition_id=r['id'],quote=r['quote'],score=1/(i+1)) for i,r in enumerate(self.rows())]
        ranked.append(dict(proposition_id='duplicate',quote=self.rows()[0]['quote'],score=1))
        labels['duplicate']=dict(labels['0'])
        ordered,n=balance(ranked,dict(sentences=labels,selection_key=SELECTION_KEY,selected=list(labels)[:6]));self.assertEqual(n,6)
        self.assertEqual({r['content_role']['primary'] for r in ordered[:n]},set(ROLES))
        self.assertNotIn('duplicate',[r['proposition_id'] for r in ordered[:n]])
        self.assertIn(ordered[n-1]['content_role']['primary'],{'contribution','conclusion'})
        self.assertEqual(ordered[n-1]['content_role']['primary'],'conclusion')
        _,n=balance(ranked,dict(sentences=labels));self.assertEqual(n,0)

    def test_selected_role_review_cannot_invent_ids_or_duplicate_sentences(self):
        labels=validate(self.annotations(),self.rows())
        self.assertEqual(validate_selection(dict(selected=['0','1','3']),labels),['0','1','3'])
        for ids in [['foreign'],['1','1'],[],list(labels)+['x','y','z']]:
            with self.assertRaises(ValueError):validate_selection(dict(selected=ids),labels)
        ranked=[dict(proposition_id=r['id'],quote=r['quote'],score=1) for r in self.rows()]
        report=dict(sentences=labels,selection_key=SELECTION_KEY,selected=['0','1','3','4'])
        ordered,n=balance(ranked,report)
        self.assertEqual(n,4)
        self.assertEqual({r['proposition_id'] for r in ordered[:n]},set(report['selected']))
        self.assertNotIn('contribution',{r['content_role']['primary'] for r in ordered[:n]})

    def test_redundant_role_list_and_over_budget_are_recovered(self):
        rows=self.rows(); value=self.annotations()
        value['sentences'][0]['roles']=['method']
        labels=validate(value,rows)
        self.assertEqual(labels['0']['roles'],['background','method'])
        for i in range(6,12):
            labels[str(i)]=dict(labels['0'])
        result=validate_selection({'selected':[str(i) for i in range(12)]},labels)
        self.assertEqual(len(result),8)
        self.assertEqual({labels[i]['primary'] for i in result},set(ROLES))

    def test_report_invalidated_by_source_edit_and_not_model_call_on_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'inputs').mkdir();paper=run/'inputs/paper.pdf';paper.write_bytes(b'synthetic')
            props=[dict(source='paper',proposition_id=r['id'],quote=r['quote'],pdf_page=1,section_role='body',concept_ids=[r['id']],atomicity='model_semantic_claim_group') for r in self.rows()]
            report=dict(selection_key=SELECTION_KEY,selected=[r['id'] for r in self.rows()],prompt_key=PROMPT_KEY,paper_sha256=digest(paper),source_key=fingerprint(candidate_rows(props)),sentences=validate(self.annotations(),self.rows()),counts={},policy='author_stated')
            path=run/'analysis/paper_content_roles/report.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(report))
            self.assertTrue(read_roles(paper,props))
            ranking=rank_for_views(props,abstract=dict(text=props[0]['quote']),paper_path=paper,figure_context={})
            self.assertEqual(ranking['method'],'paper_content_role_reviewed_selection');self.assertEqual(ranking['recommended_limit'],6)
            self.assertEqual({r['content_role']['primary'] for r in ranking['sources']['paper'][:6]},set(ROLES))
            props[0]['quote']='Changed source.';self.assertFalse(read_roles(paper,props))

if __name__=='__main__':unittest.main()
