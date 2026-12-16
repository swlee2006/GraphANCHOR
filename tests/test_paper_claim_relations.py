"""E links require source evidence, correct direction and source-bound caching."""
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from paper_claim_relations import validate,validate_final,salvage,project,read_report,PROMPT_KEY,FINAL_KEY
from stable_qwen import atomic_json,fingerprint

class PeerRelationTests(unittest.TestCase):
    def fixture(self):
        targets=[dict(id='result',quote='After five minutes restudying improved recall.'),dict(id='claim',quote='Testing improves durable learning.')]
        pairs=[dict(id='p',left='result',right='claim')]
        row=dict(id='p',type='qualifies',direction='left_to_right',scope='compatible',prominence='main',left_evidence='restudying improved recall',right_evidence='Testing improves durable learning',explanation='짧은 지연의 관찰 결과가 일반적 학습 향상 결론의 적용 조건을 제한합니다.')
        return targets,pairs,row
    def test_false_evidence_cannot_make_a_layout_edge(self):
        targets,pairs,row=self.fixture()
        for change in [dict(left_evidence='An invented trial.'),dict(scope='insufficient_context'),dict(direction='none'),dict(id='foreign')]:
            value=dict(row,**change)
            with self.assertRaises(ValueError):validate(dict(relations=[value]),pairs,targets)
            recovered=salvage(dict(relations=[value]),pairs,targets)
            self.assertEqual(recovered['p']['type'],'none');self.assertEqual(recovered['p']['status'],'unassessed')
            view=project(dict(relations=list(recovered.values())),[dict(proposition_id='result'),dict(proposition_id='claim')])
            self.assertEqual(view['relations'],[]);self.assertEqual(view['unassessed_pairs'],1)
    def test_condition_is_actor_not_the_conclusion_it_limits(self):
        targets,pairs,row=self.fixture();proposal=validate(dict(relations=[dict(row,direction='right_to_left')]),pairs,targets)['p']
        final=validate_final(dict(decisions=[dict(id='p',type='qualifies',actor='left',reason='짧은 지연에서 재학습이 낫다는 관찰이 일반 결론의 적용 범위를 제한합니다.')]),[proposal])['p']
        self.assertEqual(final['direction'],'left_to_right')
        self.assertEqual(final['left_evidence'],row['left_evidence'])
        with self.assertRaises(ValueError):validate_final(dict(decisions=[dict(id='foreign',type='evidence_for',actor='left',reason='이 결과가 주장을 뒷받침합니다.')]),[proposal])
    def test_none_does_not_generate_an_edge_from_stray_model_prose(self):
        targets,pairs,row=self.fixture();row.update(type='none',direction='left_to_right')
        value=validate(dict(relations=[row]),pairs,targets)['p'];self.assertEqual(value['direction'],'none');self.assertEqual(value['left_evidence'],'')
        self.assertEqual(project(dict(relations=[value]),[dict(proposition_id='result'),dict(proposition_id='claim')])['relations'],[])
    def test_expanded_view_never_treats_unreviewed_pairs_as_completed(self):
        targets,pairs,row=self.fixture()
        view=project(dict(relations=[dict(row,left='result',right='claim')]),[dict(proposition_id=id) for id in ['result','claim','outside']])
        self.assertEqual(view['status'],'partially_reviewed');self.assertEqual(view['reviewed_pairs'],1);self.assertEqual(view['unassessed_pairs'],2)

    def test_changed_source_or_incomplete_final_review_is_not_used(self):
        targets,pairs,row=self.fixture()
        with tempfile.TemporaryDirectory() as tmp,patch('paper_claim_relations.plan',return_value=(targets,pairs)):
            path=Path(tmp)/'analysis/paper_claim_relations/report.json'
            report=dict(prompt_key=PROMPT_KEY,final_key=FINAL_KEY,source_key=fingerprint(targets),relations=[row])
            atomic_json(path,report);self.assertEqual(read_report(tmp),report)
            atomic_json(path,dict(report,source_key='changed'));self.assertEqual(read_report(tmp),{})
            atomic_json(path,dict(report,final_key='old'));self.assertEqual(read_report(tmp),{})

    def test_selection_change_preserves_only_pairs_with_unchanged_sources(self):
        targets,pairs,row=self.fixture()
        validated=validate(dict(relations=[row]),pairs,targets)['p']
        report=dict(prompt_key=PROMPT_KEY,final_key=FINAL_KEY,source_key=fingerprint(targets),
                    targets=targets,relations=[validated])
        expanded=[*targets,dict(id='new',quote='Another study reported a different result.')]
        renamed=[dict(targets[0],quote='After five minutes testing improved recall.'),*expanded[1:]]
        with tempfile.TemporaryDirectory() as tmp:
            atomic_json(Path(tmp)/'analysis/paper_claim_relations/report.json',report)
            with patch('paper_claim_relations.plan',return_value=(expanded,pairs)):
                self.assertEqual(read_report(tmp)['relations'],[validated])
            with patch('paper_claim_relations.plan',return_value=(renamed,pairs)):
                self.assertEqual(read_report(tmp),{})

if __name__=='__main__':unittest.main()
