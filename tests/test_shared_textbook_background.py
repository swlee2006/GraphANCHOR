import copy
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from shared_textbook_background import components,shared_plan,payload,validate,report_for,read_report,share_initial_candidates,batches_for,VERSION
from stable_qwen import fingerprint
from background_requirements import units_from_D


class SharedBackgroundTests(unittest.TestCase):
    def test_source_review_can_only_narrow_an_existing_nonterm_support_span(self):
        task=self.task();rows,errors=validate(self.answer(),[task]);self.assertFalse(errors)
        row=rows['p']['covered'][0];row.update(function='elaborates',target_parts=[task['components'][0]])
        result=dict(events=[],concepts=[]);report=report_for([task],rows,fingerprint(units_from_D(result)))
        signature=fingerprint(dict(target_id='p',support=row))
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'document_background';folder.mkdir()
            (folder/'report.json').write_text(json.dumps(report))
            audit=dict(report_fingerprint=fingerprint(report),narrowed_supports=[dict(support_fingerprint=signature,target_phrase='delayed retention',explanation='Limited background only.')])
            path=folder/'source_review_exclusions.json';path.write_text(json.dumps(audit))
            projected=read_report(tmp,result)['goals'][0]
            self.assertEqual(projected['coverage']['covered'][0]['target_parts'][0]['text'],'delayed retention')
            self.assertEqual(projected['questions'][0]['answers'][0]['review']['evidence_target'],'delayed retention')
            audit['narrowed_supports'][0]['target_phrase']='invented content';path.write_text(json.dumps(audit))
            self.assertEqual(read_report(tmp,result)['goals'][0]['coverage']['covered'][0]['target_parts'],row['target_parts'])

    def test_definition_scope_review_preserves_function_and_raw_report(self):
        task=self.task();rows,errors=validate(self.answer(),[task]);self.assertFalse(errors)
        row=rows['p']['covered'][0];row.update(function='defines_term',target_parts=[task['components'][0]])
        result=dict(events=[],concepts=[]);report=report_for([task],rows,fingerprint(units_from_D(result)))
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'document_background';folder.mkdir();path=folder/'report.json';path.write_text(json.dumps(report))
            audit=dict(report_fingerprint=fingerprint(report),narrowed_supports=[dict(support_fingerprint=fingerprint(dict(target_id='p',support=row)),target_phrase='delayed retention',explanation='Only this term is explained.')])
            (folder/'source_review_exclusions.json').write_text(json.dumps(audit))
            projected=read_report(tmp,result)['goals'][0]['coverage']['covered'][0]
            self.assertEqual(projected['function'],'defines_term')
            self.assertEqual(projected['target_parts'][0]['text'],'delayed retention')
            self.assertEqual(json.loads(path.read_text()),report)

    def test_source_review_exclusion_is_bound_to_report_and_removes_explorer_answer(self):
        task=self.task();rows,errors=validate(self.answer(),[task]);self.assertFalse(errors)
        result=dict(events=[],concepts=[])
        report=report_for([task],rows,fingerprint(units_from_D(result)))
        row=report['goals'][0]['coverage']['covered'][0]
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'document_background';folder.mkdir()
            path=folder/'report.json';path.write_text(json.dumps(report))
            review=dict(report_fingerprint=fingerprint(report),rejections=[dict(
                support_fingerprint=fingerprint(dict(target_id='p',support=row)),reason='Definition does not explain this condition.')])
            audit=folder/'source_review_exclusions.json';audit.write_text(json.dumps(review))
            projected=read_report(tmp,result)
            self.assertEqual(projected['goals'][0]['coverage']['covered'],[])
            self.assertEqual(projected['goals'][0]['coverage']['status'],'not_reviewed')
            self.assertEqual(projected['goals'][0]['questions'][0]['answers'],[])
            self.assertEqual(json.loads(path.read_text()),report)
            review['report_fingerprint']='stale';audit.write_text(json.dumps(review))
            self.assertEqual(read_report(tmp,result),report)

    def test_document_E_batches_bound_output_size_without_dropping_targets(self):
        tasks=[self.task() for _ in range(15)]
        batches=batches_for(tasks)
        self.assertEqual(sum(len(batch) for batch in batches),15)
        self.assertLessEqual(max(map(len,batches)),6)

    def task(self):
        target=dict(id='p',source='paper',quote='Testing improves delayed retention.',types=['observation'],concept_ids=['test','retention'],event_ids=['pe'],
            frames=[dict(event_id='pe',predicate='improves',types=['observation'],roles=[dict(role='ARG0',text='Testing'),dict(role='ARG1',text='delayed retention')],qualifiers=[])])
        book=dict(id='b',source='base',quote='Retrieval is access to stored information.',pdf_page=10,heading_path=['Memory'],types=['definition'],event_ids=['be'],
            frames=[dict(event_id='be',predicate='is',types=['definition'],roles=[dict(role='ARG0',text='Retrieval'),dict(role='ARG1',text='access to stored information')],qualifiers=[])])
        goal=dict(number=1,event_id='pe',target=target,requirements=[dict(id='n',category='term_meaning',question='Meaning?',focus=['Testing'])])
        return dict(goal=goal,components=components(target),candidates=[book])

    def answer(self):
        return dict(a=[dict(i=0,covered=[dict(parts=[1],b=0,frames=[0],function='defines_term',what='Defines a basic retrieval process.',scope='general_principle',limit='Does not explain the delayed advantage.')],
                           uncovered=[dict(parts=[2],what='Why delayed retention improves is not answered.',reason='not_in_candidates')])])

    def test_explained_and_unexplained_target_parts_survive_report(self):
        task=self.task();rows,errors=validate(self.answer(),[task]);self.assertFalse(errors)
        result=report_for([task],rows,'source')
        coverage=result['goals'][0]['coverage']
        self.assertEqual(coverage['covered'][0]['target_parts'][0]['text'],'Testing')
        self.assertTrue(any('delayed retention' in r['target_parts'][0]['text'] for r in coverage['uncovered']))
        self.assertEqual(coverage['status'],'partial')
        self.assertEqual(result['goals'][0]['questions'][0]['answers'][0]['review']['background_event_ids'],['be'])

    def test_omitted_components_are_unknown_not_implicitly_explained(self):
        rows,_=validate(self.answer(),[self.task()])
        self.assertTrue(any(r['reason']=='not_assessed' for r in rows['p']['uncovered']))

    def test_bad_reference_and_unlimited_generalization_are_rejected(self):
        for field,value in [('frames',[99]),('parts',[99]),('b',99),('scope','invented_scope'),('limit','')]:
            raw=self.answer();raw['a'][0]['covered'][0][field]=value
            rows,errors=validate(raw,[self.task()]);self.assertFalse(rows);self.assertTrue(errors)

    def test_negative_scope_is_never_published_as_support(self):
        raw=self.answer();raw['a'][0]['covered'][0]['scope']='scope_mismatch'
        rows,errors=validate(raw,[self.task()]);self.assertFalse(errors)
        self.assertFalse(rows['p']['covered']);self.assertEqual(rows['p']['status'],'unanswered')
        self.assertTrue(any(x['reason']=='scope_mismatch' for x in rows['p']['uncovered']))

    def test_same_quotation_in_different_units_keeps_candidate_identity(self):
        left=self.task();right=copy.deepcopy(left);right['goal']['target']['id']='p2'
        right['candidates'][0]['id']='b2';right['candidates'][0]['event_ids']=['be2'];right['candidates'][0]['frames'][0]['event_id']='be2'
        raw=self.answer();raw['a'][0]['i']=1;raw['a'][0]['covered'][0]['b']=1
        rows,errors=validate(raw,[left,right]);self.assertFalse(errors);self.assertEqual(rows['p2']['covered'][0]['unit_id'],'b2')

    def test_foreign_candidate_cannot_be_attached_to_another_target(self):
        left=self.task();right=copy.deepcopy(left);right['goal']['target']['id']='p2';right['candidates'][0]['id']='b2'
        raw=self.answer();raw['a'][0]['covered'][0]['b']=1
        rows,errors=validate(raw,[left,right]);self.assertFalse(rows);self.assertTrue(errors)

    def test_identical_term_searches_share_but_different_nonterm_frames_do_not(self):
        task=self.task();first=task['goal'];second=copy.deepcopy(first)
        second['target']['id']='p2';second['target']['frames'][0]['qualifiers']=[dict(role='ARGM-TMP',text='after one week')]
        for g in (first,second):g['requirements'].append(dict(id='mechanism_'+g['target']['id'],category='mechanism',question='How?',focus=['Testing']))
        plan,queries,members=shared_plan(dict(goals=[first,second]),dict(test='Testing',retention='retention'))
        self.assertEqual(len(queries),4)
        shared=Counter(m['shared_id'] for m in members)
        self.assertEqual(sorted(shared.values()),[1,1,2,2])

    def test_candidate_registry_reuses_D_text_across_tasks(self):
        a=self.task();b=copy.deepcopy(a);b['goal']['target']['id']='p2'
        wire=payload([a,b]);self.assertEqual(len(wire['textbook']),1);self.assertEqual(len(wire['tasks']),2)

    def test_shared_pool_is_explicit_and_does_not_expand_deferred_tasks(self):
        a=self.task();b=copy.deepcopy(a);b['candidates'][0]['id']='b2'
        later=copy.deepcopy(a);later['candidates']=[]
        expanded=share_initial_candidates([a,b,later],2)
        self.assertEqual({u['id'] for u in expanded[0]['candidates']},{'b','b2'})
        self.assertFalse(expanded[2]['candidates']);self.assertEqual(len(a['candidates']),1)

    def test_source_changes_invalidate_saved_coverage(self):
        result=dict(events=[],concepts=[])
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)/'document_background';folder.mkdir()
            path=folder/'report.json';path.write_text(json.dumps(dict(version=VERSION,source_key=fingerprint(units_from_D(result)))),encoding='utf-8')
            self.assertIsNotNone(read_report(root,result))
            path.write_text(json.dumps(dict(version=VERSION,source_key='other source')),encoding='utf-8')
            self.assertIsNone(read_report(root,result))

    def test_definition_target_is_not_transferable_to_a_different_term(self):
        task=self.task();task['candidates'][0]['frames'][0]['defined_term']='retrieval'
        rows,errors=validate(self.answer(),[task]);self.assertFalse(errors)
        self.assertFalse(rows['p']['covered']);self.assertEqual(rows['p']['transport_notes'][0]['action'],'definition_target_not_aligned')

if __name__=='__main__':unittest.main()
