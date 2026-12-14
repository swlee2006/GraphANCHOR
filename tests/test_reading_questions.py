import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import reading_questions as rq
from test_background_requirements import BackgroundTests


class ReadingQuestionTests(unittest.TestCase):
    def data(self):return BackgroundTests().data()

    def plan(self,data=None):
        with patch.object(rq,'project_concepts',return_value=dict(claims=[dict(number=1,event_id='p',proposition_id='target')])):
            return rq.make_plan(data or self.data(),{})

    def rows(self,goal):
        return [dict(id=c['id'],status='partial',function='explains_mechanism',aspect='retrieval',
            explanation='A component explanation',limitation='Not the full experimental result',
            evidence_target='Memory retrieval',evidence_candidate='Memory retrieval',
            target_event_ids=['p'],background_event_ids=c['unit']['event_ids'])
            for q in goal['questions'] for c in q['candidates']]

    def test_question_kind_and_reading_purpose_are_independent_of_D_type(self):
        plan=self.plan();goal=plan['goals'][0]
        how=[q for q in goal['questions'] if q['kind']=='how']
        self.assertEqual({q['purpose'] for q in how},{'paper_analysis','concept_review'})
        self.assertEqual(len({q['id'] for q in goal['questions']}),len(goal['questions']))
        self.assertNotIn('when',{q['kind'] for q in goal['questions']})
        self.assertIn('where',{q['kind'] for q in goal['questions']})
        self.assertTrue(all(not q['candidates'] for q in goal['questions'] if q['mode']=='source_location'))
        self.assertIn('Question wording',rq.SYSTEM)

    def test_time_and_location_questions_require_D_qualifiers(self):
        data=self.data();data['events'][0]['qualifiers']=[dict(role='ARGM-TMP',text='after five minutes'),dict(role='ARGM-LOC',text='in the laboratory')]
        goal=self.plan(data)['goals'][0]
        self.assertTrue(any(q['kind']=='when' for q in goal['questions']))
        self.assertTrue(any(q['kind']=='where' and q['purpose']=='paper_analysis' for q in goal['questions']))

    def test_question_and_preferred_source_reach_E_not_only_whole_claim(self):
        goal=self.plan()['goals'][0];payload=json.loads(rq.messages(goal)[1]['content'])
        self.assertEqual(payload['target']['id'],'target')
        self.assertTrue(all(q['kind'] in rq.KINDS and q['question'] and q['purpose'] in rq.PURPOSES for q in payload['questions']))
        self.assertTrue(all(q['preferred_source']=='base' for q in payload['questions'] if q['purpose']=='concept_review'))
        self.assertTrue(any(u['source']=='paper' for u in payload['candidates']))
        self.assertTrue(any(u['source']=='base' for u in payload['candidates']))

    def test_what_review_prefers_explicit_definition_of_a_focus_term(self):
        data=self.data();gloss=copy.deepcopy(data['events'][-1])
        gloss.update(event_id='gloss',proposition_id='glossary',quote='Access to stored information.',knowledge_types=['definition'],definition_concept_id='base_c')
        data['events'].append(gloss)
        question=next(q for q in self.plan(data)['goals'][0]['questions'] if q['kind']=='what' and q['purpose']=='concept_review')
        books=[c for c in question['candidates'] if c['unit']['source']=='base']
        self.assertEqual(books[0]['unit']['id'],'glossary')
        self.assertIn('explicit_definition_target_matches_D_focus_phrase',books[0]['retrieval_channels'])

    def test_cache_seed_reuses_only_identical_scoped_requests(self):
        plan=self.plan();goal=plan['goals'][0]
        scoped=dict(goal,questions=[q for q in goal['questions'] if q['kind']=='how' and q['purpose']=='concept_review'])
        rows=self.rows(scoped);model='fixture-not-model-evaluation'
        saved=dict(model=model,served_model=model,finish_reason='stop',raw=json.dumps(dict(answers=rows)),
            requested_question_ids=[q['id'] for q in scoped['questions']],request_parameters=dict(max_tokens=6144),
            input_key=rq.fingerprint(dict(messages=rq.messages(scoped),model=model,version=rq.VERSION,max_tokens=6144)))
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);old=root/'old';new=root/'new'
            rq.atomic_json(old/'plan.json',plan);rq.atomic_json(old/'responses/target__fixture.json',saved)
            changed=copy.deepcopy(plan);changed['goals'][0]['questions'][0]['question']='A different WHAT question'
            rq.atomic_json(new/'plan.json',changed);rq.seed_responses(changed,new)
            self.assertTrue((new/'responses/target__fixture.json').exists())
            report=rq.report_for(changed,new)
            self.assertTrue(any(a['status']=='partial' for q in report['goals'][0]['questions'] for a in q['answers']))
            different=copy.deepcopy(changed)
            for q in different['goals'][0]['questions']:
                if q['kind']=='how':q['focus']=['changed focus']
            destination=root/'different';rq.atomic_json(destination/'plan.json',different);rq.seed_responses(different,destination)
            self.assertFalse((destination/'responses/target__fixture.json').exists())

    def test_ungrounded_answers_unknown_frames_and_missing_limits_rejected_per_item(self):
        goal=self.plan()['goals'][0];rows=self.rows(goal)
        self.assertTrue(rq.validate_answers(dict(answers=rows),goal)[0])
        for field,value in [('evidence_candidate','invented text'),('target_event_ids',['unknown']),('limitation','')]:
            bad=copy.deepcopy(rows);bad[0][field]=value
            valid,errors=rq.validate_answers(dict(answers=bad),goal)
            self.assertEqual(len(valid),len(rows)-1);self.assertEqual(len(errors),1)
        self.assertEqual(rq.validate_answers(rows,goal),rq.validate_answers(dict(answers=rows),goal))

    def test_source_location_comes_only_from_answered_book_units(self):
        plan=self.plan();goal=plan['goals'][0];rows=self.rows(goal)
        with tempfile.TemporaryDirectory() as folder:
            before=rq.report_for(plan,folder)
            self.assertFalse(next(q for q in before['goals'][0]['questions'] if q['mode']=='source_location')['answers'])
            model='fixture-not-a-model-evaluation'
            saved=dict(model=model,served_model=model,finish_reason='stop',raw=json.dumps(dict(answers=rows)),
                input_key=rq.fingerprint(dict(messages=rq.messages(goal),model=model,version=rq.VERSION,max_tokens=6144)))
            rq.atomic_json(Path(folder)/'responses/target.json',saved)
            report=rq.report_for(plan,folder)
            locations=next(q for q in report['goals'][0]['questions'] if q['mode']=='source_location')['answers']
            self.assertTrue(locations);self.assertTrue(all(a['unit']['source']=='base' for a in locations))
            self.assertTrue(all(a['location']['pdf_page']==1 for a in locations))
            links=rq.relation_report(report)['links']
            self.assertTrue(all(l['question_id'] and l['purpose'] for l in links))
            self.assertFalse(any(l['question_kind']=='where' for l in links))

    def test_missing_or_duplicate_ids_do_not_discard_other_grounded_rows(self):
        goal=self.plan()['goals'][0];rows=self.rows(goal)
        valid,errors=rq.validate_answers(dict(answers=rows[1:]),goal)
        self.assertEqual(len(valid),len(rows)-1);self.assertEqual(errors[0]['id'],rows[0]['id'])
        valid,errors=rq.validate_answers(dict(answers=rows+[rows[0]]),goal)
        self.assertEqual(len(valid),len(rows)-1)
        self.assertFalse(any(r['id']==rows[0]['id'] for r in valid))

    def test_negative_judgment_never_becomes_an_explanatory_link(self):
        plan=self.plan();goal=plan['goals'][0];rows=self.rows(goal)
        for row in rows:row.update(status='related',function='defines_term')
        valid,errors=rq.validate_answers(dict(answers=rows),goal)
        self.assertEqual(len(valid),len(rows));self.assertFalse(errors)
        goal=dict(goal,questions=[dict(q,answers=[dict(c,status='related',review=rows[0]) for c in q['candidates']]) for q in goal['questions']])
        self.assertFalse(rq.relation_report(dict(source_key=plan['source_key'],goals=[goal],semantic_status='fixture'))['links'])

    def test_question_progress_distinguishes_partial_validation_and_transport_failure(self):
        plan=self.plan();goal=plan['goals'][0]
        scoped=dict(goal,questions=[next(q for q in goal['questions'] if q['kind']=='how' and q['purpose']=='concept_review')])
        rows=self.rows(scoped);rows[-1]['evidence_candidate']='fabricated quote'
        model='fixture-not-model-evaluation'
        saved=dict(model=model,served_model=model,finish_reason='stop',status='partial',raw=json.dumps(dict(answers=rows)),
            requested_question_ids=[scoped['questions'][0]['id']],request_parameters=dict(max_tokens=6144),
            input_key=rq.fingerprint(dict(messages=rq.messages(scoped),model=model,version=rq.VERSION,max_tokens=6144)))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'responses/target__fixture.json';rq.atomic_json(path,saved)
            q=next(q for q in rq.report_for(plan,folder)['goals'][0]['questions'] if q['id']==scoped['questions'][0]['id'])
            self.assertEqual(q['analysis']['status'],'partial')
            self.assertEqual(q['analysis']['reviewed'],len(rows)-1)
            self.assertTrue(q['analysis']['validation_errors'])
            self.assertTrue(any(a['status']=='partial' for a in q['answers']))
            saved.update(status='failed',finish_reason=None,error_type='APITimeoutError');saved.pop('raw')
            rq.atomic_json(path,saved)
            q=next(q for q in rq.report_for(plan,folder)['goals'][0]['questions'] if q['id']==scoped['questions'][0]['id'])
            self.assertEqual(q['analysis']['status'],'failed')
            self.assertEqual(q['analysis']['last_attempt']['error_type'],'APITimeoutError')

    def test_complete_negative_review_is_not_a_generation_failure(self):
        plan=self.plan();goal=plan['goals'][0];rows=self.rows(goal)
        for row in rows:row.update(status='related',function='related_only')
        model='fixture-not-model-evaluation'
        with tempfile.TemporaryDirectory() as folder:
            rq.atomic_json(Path(folder)/'responses/target.json',dict(model=model,served_model=model,finish_reason='stop',raw=json.dumps(dict(answers=rows)),
                input_key=rq.fingerprint(dict(messages=rq.messages(goal),model=model,version=rq.VERSION,max_tokens=6144))))
            report=rq.report_for(plan,folder)
        self.assertTrue(all(q['analysis']['status']=='complete' for q in report['goals'][0]['questions'] if q['mode']=='semantic' and q['answers']))
        self.assertFalse(rq.relation_report(report)['links'])

    def test_prior_raw_failures_preserved_and_connection_failure_stops_queue(self):
        plan=self.plan();plan['goals'].append(copy.deepcopy(plan['goals'][0]));plan['goals'][1]['target']['id']='second'
        async def fail(*args,**kwargs):raise RuntimeError('offline')
        with tempfile.TemporaryDirectory() as folder,patch('background_claim_relations.request_stream',side_effect=fail) as call,patch('background_claim_relations.safe_error',return_value=dict(error_type='APIConnectionError')):
            rq.infer(plan,folder)
            self.assertEqual(call.call_count,1)


if __name__=='__main__':unittest.main()
