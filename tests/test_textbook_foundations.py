import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from textbook_foundations import broaden_plan,preserve_candidates
from test_reading_questions import ReadingQuestionTests
from reading_questions import validate_answers,relation_report
from reading_question_wire import decode_compact


class FoundationTests(unittest.TestCase):
    def test_observation_can_require_terms_and_underlying_principles(self):
        plan=dict(goals=[dict(target=dict(id='p',types=['observation'],concept_ids=['memory']),requirements=[])])
        changed=broaden_plan(plan)
        self.assertEqual([n['category'] for n in changed['goals'][0]['requirements']],['term_meaning','mechanism'])
        self.assertFalse(plan['goals'][0]['requirements'])

    def test_mismatched_or_unknown_scope_cannot_be_accepted(self):
        helper=ReadingQuestionTests();goal=helper.plan()['goals'][0]
        for q in goal['questions']:q['alignment_required']=True
        rows=helper.rows(goal)
        for row in rows:row.update(scope_match='general_principle',scope_note='Named structure only; not the whole finding.')
        self.assertFalse(validate_answers(dict(answers=rows),goal)[1])
        rows[0]['scope_match']='different_scope'
        valid,errors=validate_answers(dict(answers=rows),goal)
        self.assertEqual(len(valid),len(rows)-1);self.assertTrue(errors)
        rows[0].update(scope_match='unknown')
        self.assertTrue(validate_answers(dict(answers=rows),goal)[1])

    def test_scope_checks_survive_compact_transport(self):
        goal=ReadingQuestionTests().plan()['goals'][0]
        for q in goal['questions']:q['alignment_required']=True
        row=[0,'scope_mismatch','related_only','different system','not the named process','',
            'Memory retrieval','Memory retrieval',[0],[0],'different_scope','Same name but a different system.']
        decoded=decode_compact(dict(a=[row]),goal)
        self.assertEqual(decoded['answers'][0]['scope_match'],'different_scope')
        with self.assertRaises(ValueError):decode_compact(dict(a=[row[:10]]),goal)

    def test_target_component_cannot_be_replaced_with_another_quote(self):
        helper=ReadingQuestionTests();goal=helper.plan()['goals'][0]
        for q in goal['questions']:q.update(alignment_required=True,target_anchor='Memory retrieval')
        rows=helper.rows(goal)
        for row in rows:row.update(scope_match='general_principle',scope_note='Named component only.')
        self.assertFalse(validate_answers(dict(answers=rows),goal)[1])
        rows[0]['evidence_target']='memory retention'
        self.assertTrue(validate_answers(dict(answers=rows),goal)[1])

    def test_frame_evidence_is_copied_from_original_D_not_model_strings(self):
        helper=ReadingQuestionTests();goal=helper.plan()['goals'][0]
        for q in goal['questions']:q.update(alignment_required=True,evidence_mode='frames_v1',target_anchor='Memory retrieval')
        raw=dict(a=[[0,'partial','explains_mechanism','memory','component only','not the whole finding',[0],[0],'general_principle','Limited component.']])
        decoded=decode_compact(raw,goal)['answers'][0]
        self.assertEqual(decoded['evidence_target'],'Memory retrieval')
        first=goal['questions'][0]['candidates'][0]['unit']
        self.assertIn(decoded['evidence_candidate'],first['quote'])
        invalid=copy.deepcopy(raw['a'][0]);invalid[0]=1;invalid[7]=[999]
        partial=decode_compact(dict(a=raw['a']+[invalid]),goal,partial=True)
        valid,errors=validate_answers(partial,goal)
        self.assertEqual(len(valid),1);self.assertTrue(errors)

    def test_prior_candidates_survive_only_while_actual_source_units_match(self):
        old=ReadingQuestionTests().plan();new=copy.deepcopy(old)
        q=new['goals'][0]['questions'][0];q['candidates']=[]
        units={c['unit']['id']:c['unit'] for g in old['goals'] for q in g['questions'] for c in q['candidates']}
        preserve_candidates(new,old,units)
        self.assertEqual(new['goals'][0]['questions'][0]['candidates'],old['goals'][0]['questions'][0]['candidates'])
        changed=copy.deepcopy(old);changed['goals'][0]['target']['quote']='new target'
        changed['goals'][0]['questions'][0]['candidates']=[]
        preserve_candidates(changed,old,units)
        self.assertFalse(changed['goals'][0]['questions'][0]['candidates'])

    def test_new_scope_review_supersedes_old_connections_not_raw_history(self):
        goal=dict(target=dict(id='paper'),event_id='paper_event',questions=[
            dict(id='old',category='mechanism',foundation_policy='test',answers=[dict(status='partial')]),
            dict(id='new',category='mechanism',foundation_policy='test',answers=[])])
        report=dict(goals=[goal],source_key='fixture',semantic_status='partial')
        self.assertFalse(relation_report(report)['links'])
        self.assertEqual(len(goal['questions'][0]['answers']),1)


if __name__=='__main__':unittest.main()
