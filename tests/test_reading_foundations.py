"""Joint sources stay exact and scoped; widened search is never proof of coverage."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reading_foundations import validate_answers,load_supplement,base_key,payload_for,PROMPT_KEY,VERSION
from evidence_sentences import split_sentences
from stable_qwen import atomic_json


class FoundationTests(unittest.TestCase):
    def fixture(self):
        r=dict(id='need',target='target',intent='how',type='mechanism',anchor='RNA structure',label='RNA base pairing',question='RNA의 상보적인 염기쌍은 구조에 어떻게 기여하는가?',terms=['RNA base pairing'])
        job=dict(id='1',requirement=r,target=dict(quote='The RNA structure guides a new enzyme.'),candidates={
            'C1':dict(id='publisher1',page=10,heading='Nucleic acids',sentences=['RNA folds by complementary base pairing.','Another topic is described here.','Hydrogen bonds stabilize the structure.']),
            'C2':dict(id='publisher2',page=20,heading='RNA',sentences=['RNA structure is essential for its function.'])})
        row=dict(id='1',state='partial',relevance='background',answer='partial',type='mechanism',relation='provides_principle',scope='general_principle',evidence=[dict(source='C1',sentences=[0,2]),dict(source='C2',sentences=[0])],target_span='RNA structure',what='RNA의 구조 형성에 기여하는 염기쌍과 수소결합을 설명합니다.',bridge='이 구조 원리는 논문 속 RNA 구조를 읽는 기반이 됩니다.',answered_question='RNA의 염기쌍은 구조에 어떻게 기여하는가?',limit='새 효소를 안내하는 실제 과정은 설명되지 않습니다.')
        return job,row

    def test_joint_evidence_retains_pages_and_noncontiguous_quotes_separately(self):
        job,row=self.fixture();valid,errors=validate_answers(dict(reviews=[row]),[job],'book')
        self.assertFalse(errors);sources=valid['1']['sources']
        self.assertEqual([s['pdf_page'] for s in sources],[10,10,20])
        self.assertEqual([s['quote'] for s in sources],['RNA folds by complementary base pairing.','Hydrogen bonds stabilize the structure.','RNA structure is essential for its function.'])
        self.assertNotIn('Another topic',' '.join(s['quote'] for s in sources))

    def test_foreign_source_span_and_intent_mismatch_are_not_supported(self):
        for change in [dict(target_span='fabricated English phrase'),dict(scope='different_scope'),dict(relevance='analogy'),dict(type='definition',relation='defines'),dict(evidence=[dict(source='C3',sentences=[0])]),dict(evidence=[dict(source='C1',sentences=[99])]),dict(evidence=[dict(source='C1',sentences=[True])])]:
            job,row=self.fixture();row.update(change);valid,errors=validate_answers(dict(reviews=[row]),[job],'book')
            self.assertFalse(valid);self.assertTrue(errors)

    def test_cached_supplement_is_bound_to_base_evidence_and_prompt(self):
        base=dict(source_key='paper',textbook_sha256='book',prompt_key='base-prompt',targets=[],requirements=[])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'analysis/reading_foundations/report.json'
            saved=dict(version=VERSION,prompt_key=PROMPT_KEY,base_key=base_key(base),requirements=[])
            atomic_json(path,saved);self.assertEqual(load_supplement(tmp,base),saved)
            for field in ['source_key','textbook_sha256','prompt_key']:
                self.assertFalse(load_supplement(tmp,dict(base,**{field:'changed'})))
            atomic_json(path,dict(saved,prompt_key='old'));self.assertFalse(load_supplement(tmp,base))

    def test_scientific_abbreviations_do_not_split_figure_references(self):
        text='Cas9 cleaved the target (Fig. 1A and fig. S2). The control failed (Jinek et al. 2012). Another result followed.'
        self.assertEqual(split_sentences(text),['Cas9 cleaved the target (Fig. 1A and fig. S2).','The control failed (Jinek et al. 2012).','Another result followed.'])
        self.assertEqual(' '.join(split_sentences(text)),text)

    def test_sentence_ids_are_explicit_and_korean_distortion_is_not_a_why_question(self):
        from prepared_background import question_intent
        self.assertEqual(question_intent('기억의 왜곡과 망각은 어떻게 구별되는가?','why'),'compare')
        self.assertEqual(question_intent('두 방법은 어떤 조건에서 사용되며 어떻게 다른가?','when'),'compare')
        self.assertEqual(question_intent('왜 상보성이 필요한가?','what'),'why')
        job,_=self.fixture();job['target']['source_context']='A molecular study.'
        payload=payload_for(job)
        self.assertEqual(payload['candidates'][0]['sentences'][0],dict(index=0,text='RNA folds by complementary base pairing.'))

    def test_bulleted_procedures_are_not_discarded_as_learning_objectives(self):
        import sqlite3
        from reading_foundations import candidate_passages
        rows=[('procedure','• Use elaborative rehearsal: Think about the meaning of new information and relate it to knowledge already stored in memory.'),('objective','• Describe elaborative rehearsal and define the stages of human memory.')]
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'book.sqlite3';con=sqlite3.connect(db)
            con.execute('CREATE TABLE docs(id TEXT,kind TEXT,text TEXT,heading TEXT,page INTEGER,extra TEXT)')
            con.execute("CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,kind UNINDEXED,text,heading,tokenize='porter unicode61')")
            for i,(id,text) in enumerate(rows):
                con.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)',(id,'body',text,'Memory strategies',i+1,'{}'))
                con.execute('INSERT INTO search VALUES(?,?,?,?)',(id,'body',text,'Memory strategies'))
            con.commit();con.close()
            hits=candidate_passages(db,dict(label='elaborative rehearsal',terms=['elaborative rehearsal'],intent='how'),dict(quote='Repeated studying changed delayed memory.',source_context='A learning experiment.'))
            self.assertIn('procedure',[h['id'] for h in hits]);self.assertNotIn('objective',[h['id'] for h in hits])

if __name__=='__main__':unittest.main()
