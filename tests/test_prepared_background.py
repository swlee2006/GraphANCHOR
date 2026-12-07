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
from prepared_background import validate_reviews,validate_plan,rank_sources,infer_reviews,execute,read_prepared,VERSION,PLAN,TRIAGE,DETAIL
from stable_qwen import atomic_json,fingerprint


class PreparationTests(unittest.TestCase):
    def pair(self):
        return dict(id='source-bound-pair',sentences=['DNA has two strands.','The bases pair complementarily.','RNA is single stranded.'])

    def review(self,**kwargs):
        return dict(id='source-bound-pair',state='clear',type='definition',sentences=[0,1],what='DNA의 상보적인 두 가닥 구조를 설명합니다.',limit='Cas9의 가닥별 절단은 설명하지 않습니다.',scope='general_principle',relevance='background',answer='explicit',**kwargs)

    def test_clear_background_never_accepts_wrong_scope_or_foreign_sentences(self):
        for change in [dict(scope='different_scope'),dict(scope='unknown'),dict(sentences=[3]),dict(sentences=[True]),dict(sentences=[]),dict(sentences=[0,2]),dict(id='foreign')]:
            row=self.review();row.update(change)
            valid,errors=validate_reviews(dict(reviews=[row]),[self.pair()])
            self.assertFalse(valid);self.assertTrue(errors)

    def test_grounded_contiguous_quote_and_missing_pair_detection(self):
        rows,errors=validate_reviews([self.review()],[self.pair(),dict(id='missing',sentences=['Other source.'])])
        self.assertEqual(rows['source-bound-pair']['source_quote'],'DNA has two strands. The bases pair complementarily.')
        self.assertEqual(errors,[dict(id='missing',error='Missing pair review')])

    def test_search_anchor_does_not_become_fabricated_explained_span(self):
        target=dict(id='paper',event_id='event',quote='A new protein cleaves DNA.')
        value=dict(requirements=[dict(target='paper',anchor='invented substring',type='definition',label='DNA',question='What is DNA and how is it cleaved?',terms=['DNA'])])
        r=validate_plan(value,[target])[0]
        self.assertEqual(r['anchor'],target['quote']);self.assertEqual(r['anchor_basis'],'whole_target_context')
        self.assertEqual(r['question'],"What does 'DNA' mean in this passage?")
        value['requirements'][0]['target']='another paper'
        with self.assertRaises(ValueError):validate_plan(value,[target])

    def test_matching_term_does_not_automatically_confirm_an_analogy(self):
        row=self.review();row.update(relevance='analogy',answer='explicit')
        valid,_=validate_reviews(dict(reviews=[row]),[self.pair()])
        self.assertEqual(valid[row['id']]['state'],'review')
        row.update(relevance='background',answer='partial')
        valid,_=validate_reviews(dict(reviews=[row]),[self.pair()])
        self.assertEqual(valid[row['id']]['state'],'review')

    def test_primary_term_precedes_generic_expansion(self):
        rows=[dict(id='correct',kind='body',text='Plasmids are small extrachromosomal DNA molecules in bacteria.',heading='DNA technology',page=10,extra={}),dict(id='noise',kind='body',text='A circular DNA structure contains DNA and has a circular shape.',heading='Cell biology',page=11,extra={})]
        req=dict(label='plasmid structure',terms=['plasmid','circular DNA'])
        with patch('prepared_background.connect',return_value=nullcontext(None)),patch('prepared_background.search',side_effect=lambda con,q,kind,n,**kwargs: rows if kind=='body' else []),patch('prepared_background.vocabulary_anchors',return_value=[]),patch('prepared_background.assemble_passages',side_effect=lambda db,rows:rows):
            ranked=rank_sources(None,req,dict(quote='Cas9 cleaves a plasmid.',source_context='Bacterial DNA'),limit=2)
        self.assertEqual(ranked[0]['id'],'correct')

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

    def test_changed_book_or_target_cannot_reuse_report(self):
        targets=[dict(id='t',quote='Exact source.')]
        with tempfile.TemporaryDirectory() as tmp,patch('prepared_background.initial_targets',return_value=(targets,{})),patch('prepared_background.digest',return_value='current-book'):
            path=Path(tmp)/'analysis/prepared_background/report.json'
            report=dict(version=VERSION,prompt_key=fingerprint([PLAN,TRIAGE,DETAIL]),source_key=fingerprint(targets),textbook_sha256='old-book')
            atomic_json(path,report);self.assertEqual(read_prepared(tmp),{})
            atomic_json(path,dict(report,textbook_sha256='current-book'));self.assertTrue(read_prepared(tmp))
            atomic_json(path,dict(report,textbook_sha256='current-book',source_key='another-source'));self.assertEqual(read_prepared(tmp),{})


if __name__=='__main__':unittest.main()
