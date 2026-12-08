"""Within-paper support is exact context, never automatically textbook coverage."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from paper_support import candidates,validate


class PaperSupportTests(unittest.TestCase):
    def fixture(self):
        target=dict(id='target',quote='The treatment improved delayed memory.',source_context='A delayed memory experiment.')
        paragraphs=[dict(id='p'+str(i),order=i,section_id='body',pdf_page=i+1,quote=f'Participants in group {i} received the treatment after studying. The memory test was given one day later.') for i in range(8)]
        paragraphs[3]['quote']=target['quote']+' The drug was given after study to distinguish post-learning from pre-learning effects.'
        inv=dict(sections=[dict(id='body',title='본문')],paragraphs=paragraphs)
        jobs,lookup=candidates([target],inv)
        row=dict(target='T1',source='P8',sentences=[0,1],role='experimental_setup',target_span='delayed memory',question='학습 후 투여한 실험에서는 언제 기억을 검사했는가?',explanation='학습 후 처치와 하루 후 검사를 수행한 실험 조건입니다.',limitation='이 설계만으로 처치의 효과 크기를 알 수는 없습니다.')
        return target,jobs,lookup,row

    def test_unheaded_short_paper_keeps_late_methods_and_target_paragraph_context(self):
        _,jobs,lookup,_=self.fixture()
        self.assertEqual(len(jobs[0]['candidate_ids']),8)
        self.assertIn('P8',lookup);self.assertIn('P4',lookup)

    def test_support_keeps_the_exact_source_page_and_explicit_role(self):
        _,jobs,lookup,row=self.fixture();links,errors=validate(dict(links=[row]),jobs,lookup)
        self.assertFalse(errors);self.assertEqual(links[0]['source']['pdf_page'],8)
        self.assertEqual(links[0]['source']['source'],'paper')
        self.assertEqual(links[0]['source']['quote'],' '.join(lookup['P8']['sentences']))

    def test_target_repetition_foreign_source_and_invented_indices_fail(self):
        for change in [dict(source='not-in-paper'),dict(target_span='invented result'),dict(sentences=[0,4]),dict(sentences=[True]),dict(source='P4',sentences=[0])]:
            _,jobs,lookup,row=self.fixture();row.update(change)
            links,errors=validate(dict(links=[row]),jobs,lookup);self.assertFalse(links);self.assertTrue(errors)

if __name__=='__main__':unittest.main()
