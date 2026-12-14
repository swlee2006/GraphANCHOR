"""Background evidence must retain source, question and biological scope."""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from prepared_background import validate_reviews,validate_plan,rank_sources,infer_reviews,execute,read_prepared,VERSION,PLAN,TRIAGE,DETAIL,VERIFY,BUNDLE_POLICY,BUNDLE_PROMPT_KEY,interpretation_key,reviewed_interpretations
from stable_qwen import atomic_json,fingerprint


class PreparationTests(unittest.TestCase):
    def test_knowledge_type_alias_does_not_break_question_planning(self):
        target=dict(id='paper',event_id='event',quote='Point mutations change enzyme activity.')
        row=dict(target='paper',anchor='Point mutations',type='property',label='Mutation effects',intent='property',question='단백질 기능에 어떤 영향을 주는가?',terms=['point mutation protein function'])
        result=validate_plan(dict(requirements=[row]),[target])[0]
        self.assertEqual(result['intent'],'what')
        self.assertEqual(result['type'],'property')
        self.assertNotIn('status',result)  # normalization cannot assert evidence

    def pair(self):
        return dict(id='source-bound-pair',target=dict(quote='An enzyme cleaves DNA at complementary sites.'),requirement=dict(intent='what'),sentences=['DNA has two strands.','The bases pair complementarily.','RNA is single stranded.'])

    def review(self,**kwargs):
        return dict(id='source-bound-pair',state='clear',type='definition',sentences=[0,1],what='DNA의 상보적인 두 가닥 구조를 설명합니다.',limit='Cas9의 가닥별 절단은 설명하지 않습니다.',scope='general_principle',relevance='background',answer='explicit',relation='defines',target_span='complementary sites',bridge='상보적인 염기쌍 원리는 이 표적 부위의 뜻을 이해하는 기반입니다.',answered_question='상보적인 두 가닥 구조는 무엇인가?',**kwargs)

    def test_clear_background_never_accepts_wrong_scope_or_foreign_sentences(self):
        for change in [dict(scope='different_scope'),dict(scope='unknown'),dict(sentences=[3]),dict(sentences=[True]),dict(sentences=[]),dict(sentences=[0,2]),dict(id='foreign'),dict(target_span='invented site'),dict(bridge='')]:
            row=self.review();row.update(change)
            valid,errors=validate_reviews(dict(reviews=[row]),[self.pair()])
            self.assertFalse(valid);self.assertTrue(errors)

    def test_grounded_contiguous_quote_and_missing_pair_detection(self):
        rows,errors=validate_reviews([self.review()],[self.pair(),dict(id='missing',sentences=['Other source.'])])
        self.assertEqual(rows['source-bound-pair']['source_quote'],'DNA has two strands. The bases pair complementarily.')
        self.assertEqual(errors,[dict(id='missing',error='Missing pair review')])

    def test_search_anchor_does_not_become_fabricated_explained_span(self):
        target=dict(id='paper',event_id='event',quote='A new protein cleaves DNA.')
        value=dict(requirements=[dict(target='paper',anchor='invented substring',type='definition',label='DNA',question='Why does complementary pairing allow target recognition?',intent='why',terms=['DNA'])])
        r=validate_plan(value,[target])[0]
        self.assertEqual(r['anchor'],target['quote']);self.assertEqual(r['anchor_basis'],'whole_target_context')
        self.assertEqual(r['question'],'Why does complementary pairing allow target recognition?')
        self.assertEqual(r['intent'],'why')
        value['requirements'][0]['target']='another paper'
        with self.assertRaises(ValueError):validate_plan(value,[target])

    def test_matching_term_does_not_automatically_confirm_an_analogy(self):
        row=self.review();row.update(relevance='analogy',answer='explicit')
        valid,_=validate_reviews(dict(reviews=[row]),[self.pair()])
        self.assertEqual(valid[row['id']]['state'],'review')
        row.update(relevance='background',answer='partial')
        valid,_=validate_reviews(dict(reviews=[row]),[self.pair()])
        self.assertEqual(valid[row['id']]['state'],'review')

    def test_definition_is_not_an_answer_to_why_even_if_term_matches(self):
        pair=self.pair();pair['requirement']['intent']='why'
        row=self.review();valid,_=validate_reviews(dict(reviews=[row]),[pair])
        self.assertEqual(valid[row['id']]['state'],'review')
        row.update(state='partial',answer='partial')
        valid,_=validate_reviews(dict(reviews=[row]),[pair])
        self.assertEqual(valid[row['id']]['state'],'review')
        row.update(type='model_principle',relation='provides_principle')
        valid,errors=validate_reviews(dict(reviews=[row]),[pair])
        self.assertFalse(errors);self.assertEqual(valid[row['id']]['state'],'partial')

    def test_question_intents_are_preserved_instead_of_rewritten_to_definitions(self):
        target=dict(id='paper',event_id='event',quote='An enzyme cleaves DNA under specific conditions.')
        for intent,q in [('why','왜 상보적 염기쌍이 표적 선택에 기여하는가?'),('how','어떻게 제한효소가 DNA를 절단하는가?'),('when','어떤 조건에서 표적 DNA가 절단되는가?')]:
            value=dict(requirements=[dict(target='paper',anchor='cleaves DNA',type='mechanism',label='DNA cleavage',intent=intent,question=q,terms=['DNA cleavage'])])
            r=validate_plan(value,[target])[0];self.assertEqual(r['question'],q);self.assertEqual(r['intent'],intent)

    def index(self,folder,rows):
        import sqlite3
        path=Path(folder)/'book.sqlite3';con=sqlite3.connect(path)
        con.execute('CREATE TABLE docs(id TEXT,kind TEXT,text TEXT,heading TEXT,page INTEGER,extra TEXT)')
        con.execute("CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,kind UNINDEXED,text,heading,tokenize='porter unicode61')")
        for row in rows:
            con.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)',(row['id'],row.get('kind','body'),row['text'],row['heading'],row['page'],'{}'))
            con.execute('INSERT INTO search VALUES(?,?,?,?)',(row['id'],row.get('kind','body'),row['text'],row['heading']))
        con.commit();con.close();return path

    def test_primary_term_precedes_generic_expansion(self):
        rows=[dict(id='correct',text='Plasmids are small extrachromosomal DNA molecules in bacteria.',heading='DNA technology',page=10),dict(id='noise',text='A circular DNA structure contains DNA and has a circular shape.',heading='Cell biology',page=11)]
        req=dict(label='plasmid structure',terms=['plasmid','circular DNA'])
        with tempfile.TemporaryDirectory() as tmp:
            ranked=rank_sources(self.index(tmp,rows),req,dict(quote='Cas9 cleaves a plasmid.',source_context='Bacterial DNA'),limit=2)
        self.assertEqual(ranked[0]['id'],'correct')

    def test_why_prefers_explanatory_body_and_matches_immune_immunity_stems(self):
        rows=[dict(id='body',kind='body',text='An adaptive immune response is specific because recognition depends on matching the invading pathogen; it also acquires memory.',heading='Adaptive immunity',page=10),dict(id='glossary',kind='glossary',text='An adaptive immune response has acquired specificity and memory.',heading='Adaptive immunity',page=11)]
        req=dict(label='adaptive immunity',terms=['immune recognition'],intent='why')
        with tempfile.TemporaryDirectory() as tmp:
            ranked=rank_sources(self.index(tmp,rows),req,dict(quote='The system provides adaptive immunity.',source_context='Immune recognition'),limit=2)
        self.assertEqual(ranked[0]['id'],'body')

    def test_comparison_cannot_be_satisfied_by_an_unrelated_process_explanation(self):
        pair=self.pair();pair['requirement']['intent']='compare'
        row=self.review();row.update(relation='explains_process',type='mechanism',state='partial',answer='partial')
        valid,_=validate_reviews(dict(reviews=[row]),[pair])
        self.assertEqual(valid[row['id']]['state'],'review')

    def test_pair_cache_survives_rebatching_and_never_repeats_clear_review(self):
        pair=self.pair();row=self.review();payload=dict(id=pair['id'],question='What are complementary strands?')
        short=dict(row,id='1')
        with tempfile.TemporaryDirectory() as tmp,patch('prepared_background.call',return_value=(dict(reviews=[short]),dict(requests=1,cached=0,seconds=1))) as model:
            folder=Path(tmp);valid,errors,_=infer_reviews(folder,'triage','test-system',[pair],[payload])
            self.assertFalse(errors);self.assertEqual(len(valid),1)
            infer_reviews(folder,'triage','test-system',[pair],[payload]);self.assertEqual(model.call_count,1)
            infer_reviews(folder,'triage','changed-system',[pair],[payload]);self.assertEqual(model.call_count,2)

    def test_unchanged_complete_report_makes_zero_requests(self):
        prior=dict(sharing_completed=True,counts=dict(confirmed=1),validation_errors=[],model='test',costs=[dict(requests=3)])
        with tempfile.TemporaryDirectory() as tmp,patch.dict('os.environ',{'OPENAI_MODEL':'test'}),patch('prepared_background.read_prepared',return_value=prior),patch('prepared_background.call') as model:
            r=execute(tmp);self.assertEqual(r['requests'],0);self.assertEqual(r['cached'],3);model.assert_not_called()

    def test_editorial_review_can_only_narrow_and_is_bound_to_exact_evidence(self):
        report=dict(source_key='paper',textbook_sha256='book',prompt_key='prompt',targets=[dict(id='t',quote='The target result.')],counts={},requirements=[dict(id='r',target='t',intent='how',question='어떻게 작동하는가?',status='partial',knowledge_type='mechanism',source=dict(id='s',quote='Exact source evidence.'))])
        entry=report['requirements'][0]
        edit=dict(id='r',evidence_key=interpretation_key(report,entry),status='needs_review',reason='The proposed causal bridge is not in the cited source.',wording=dict(limitation='생성된 인과적 연결은 인용된 교과서에서 확인할 수 없습니다.'))
        with tempfile.TemporaryDirectory() as tmp:
            atomic_json(Path(tmp)/'analysis/prepared_background/interpretation_reviews.json',dict(reviews=[edit]))
            value=reviewed_interpretations(tmp,report);self.assertEqual(value['counts']['needs_review'],1)
            self.assertEqual(entry['status'],'partial')  # raw model record is preserved
            changed=deepcopy(report);changed['requirements'][0]['source']['quote']='Changed source evidence.'
            self.assertEqual(reviewed_interpretations(tmp,changed)['requirements'][0]['status'],'partial')
            edit['status']='confirmed';atomic_json(Path(tmp)/'analysis/prepared_background/interpretation_reviews.json',dict(reviews=[edit]))
            self.assertEqual(reviewed_interpretations(tmp,report)['requirements'][0]['status'],'partial')

    def test_changed_book_or_target_cannot_reuse_report(self):
        targets=[dict(id='t',quote='Exact source.')]
        with tempfile.TemporaryDirectory() as tmp,patch('prepared_background.initial_targets',return_value=(targets,{})),patch('prepared_background.digest',return_value='current-book'):
            path=Path(tmp)/'analysis/prepared_background/report.json'
            report=dict(requirements=[],counts={},targets=targets,version=VERSION,prompt_key=fingerprint([PLAN,TRIAGE,DETAIL,VERIFY,BUNDLE_PROMPT_KEY]),source_key=fingerprint(targets),textbook_sha256='old-book')
            atomic_json(path,report);self.assertEqual(read_prepared(tmp),{})
            atomic_json(path,dict(report,textbook_sha256='current-book'));self.assertTrue(read_prepared(tmp))
            atomic_json(path,dict(report,textbook_sha256='current-book',source_key='another-source'));self.assertEqual(read_prepared(tmp),{})

    def test_rank_order_changes_do_not_invalidate_source_bound_reviews(self):
        targets=[dict(id='a',quote='First source.'),dict(id='b',quote='Second source.')]
        with tempfile.TemporaryDirectory() as tmp,patch('prepared_background.initial_targets',return_value=(list(reversed(targets)),{})),patch('prepared_background.digest',return_value='book'):
            report=dict(requirements=[],counts={},targets=targets,version=VERSION,prompt_key=fingerprint([PLAN,TRIAGE,DETAIL,VERIFY,BUNDLE_PROMPT_KEY]),source_key=fingerprint(targets),textbook_sha256='book')
            atomic_json(Path(tmp)/'analysis/prepared_background/report.json',report)
            self.assertTrue(read_prepared(tmp))

    def test_final_source_review_narrows_supplement_without_changing_raw_base(self):
        targets=[dict(id='t',quote='Exact source.')]
        row=dict(id='r',target='t',status='confirmed',intent='how',knowledge_type='mechanism',source=dict(quote='Different system evidence.'))
        report=dict(requirements=[],counts={},targets=targets,version=VERSION,prompt_key=fingerprint([PLAN,TRIAGE,DETAIL,VERIFY,BUNDLE_PROMPT_KEY]),source_key=fingerprint(targets),textbook_sha256='book')
        with tempfile.TemporaryDirectory() as tmp,patch('prepared_background.initial_targets',return_value=(targets,{})),patch('prepared_background.digest',return_value='book'),patch('reading_foundations.merge',return_value=dict(report,requirements=[row])),patch('background_gap_repair.merge',side_effect=lambda run,value:value):
            atomic_json(Path(tmp)/'analysis/prepared_background/report.json',report)
            atomic_json(Path(tmp)/'analysis/reading_preparation_review/editorial_reviews.json',dict(reviews=[dict(evidence_key=fingerprint(row),reject=True,reason='This source describes a different scientific system.')]))
            served=read_prepared(tmp)
            self.assertEqual(served['requirements'][0]['status'],'needs_review')
            self.assertEqual(served['counts']['confirmed'],0)
            self.assertEqual(read_prepared(tmp,include_enrichment=False)['requirements'],[])
            self.assertEqual(row['status'],'confirmed')

    def test_old_targets_are_reused_only_when_their_actual_context_is_unchanged(self):
        from prepared_background import target_record,saved_targets_match
        unit=dict(id='old',quote='An original result.',event_ids=['event'],types=['observation'],frames=[],_preparation_context='Original context.')
        saved=[target_record(unit,'event')]
        self.assertTrue(saved_targets_match(saved,[dict(id='new')],{'old':unit}))
        self.assertFalse(saved_targets_match(saved,[],{'old':dict(unit,_preparation_context='Changed context.')}))


if __name__=='__main__':unittest.main()
