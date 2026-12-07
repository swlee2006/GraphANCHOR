"""A high-level comparison must retain separate, verifiable source citations."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from prepared_background_bundles import complete
from prepared_background import validate_reviews,words,sentences


class JointComparisonTests(unittest.TestCase):
    def fixture(self):
        sources=[dict(id='s1',source_document_id='publisher1',quote='Consolidation transfers new learning into long-term memory.',pdf_page=1,heading_path=['Memory'],types=['definition']),dict(id='s2',source_document_id='publisher2',quote='Retrieval accesses stored information.',pdf_page=2,heading_path=['Memory'],types=['definition'])]
        entries=[dict(id='a'+str(i),target='t',intent='what',status='confirmed',source=s) for i,s in enumerate(sources)]
        entries.append(dict(id='compare',target='t',anchor='consolidation',intent='compare',status='needs_review',question='공고화와 인출은 어떤 과정인가?',label='Consolidation and retrieval',terms=['consolidation','retrieval']))
        targets=[dict(id='t',quote='Caffeine affects consolidation of long-term memories.',source_context='A learning experiment.')]
        row=dict(id='1',state='clear',relevance='background',answer='explicit',type='comparison',relation='contrasts',evidence=[dict(source='1',sentences=[0]),dict(source='2',sentences=[0])],target_span='consolidation',what='공고화는 장기기억 형성, 인출은 저장된 정보에 대한 접근으로 비교된다.',bridge='이 두 과정을 구분하면 논문이 주장하는 학습 후 변화와 기억 검사에서의 접근을 구별할 기반이 된다.',answered_question='공고화와 인출은 어떤 점에서 구분되는가?',limit='카페인의 생물학적 작용 기전은 설명되지 않는다.',scope='general_principle')
        return targets,entries,row

    def test_comparison_keeps_two_quotes_and_pages_instead_of_a_fabricated_merged_quote(self):
        targets,entries,row=self.fixture();original=deepcopy(entries)
        request=Mock(return_value=(dict(reviews=[row]),dict(requests=1,cached=0,seconds=0)))
        with tempfile.TemporaryDirectory() as tmp:
            result,_,errors=complete(Path(tmp),targets,entries,'book',request,validate_reviews,words,sentences)
        self.assertFalse(errors);self.assertEqual(entries,original)
        compared=result[-1];self.assertEqual(compared['route'],'joint_textbook_comparison')
        self.assertEqual([s['pdf_page']for s in compared['sources']],[1,2])
        self.assertEqual([s['quote']for s in compared['sources']],[e['source']['quote']for e in entries[:2]])
        self.assertEqual(compared['knowledge_type'],'comparison')
        self.assertEqual([s['types']for s in compared['sources']],[['definition'],['definition']])

    def test_nonadjacent_sentences_are_separate_exact_quotations(self):
        targets,entries,row=self.fixture()
        entries[1]['source']['quote']='Storage retains information. A separate contextual statement. Retrieval accesses stored information.'
        row['evidence'][1]['sentences']=[0,2]
        request=Mock(return_value=(dict(reviews=[row]),dict(requests=1,cached=0,seconds=0)))
        with tempfile.TemporaryDirectory() as tmp:
            result,_,errors=complete(Path(tmp),targets,entries,'book',request,validate_reviews,words,sentences)
        self.assertFalse(errors);self.assertEqual(len(result[-1]['sources']),3)
        self.assertEqual([s['quote']for s in result[-1]['sources'][1:]],['Storage retains information.','Retrieval accesses stored information.'])

    def test_optional_joint_generation_failure_keeps_verified_individual_results(self):
        targets,entries,_=self.fixture();request=Mock(side_effect=ValueError('invalid JSON'))
        with tempfile.TemporaryDirectory() as tmp:
            result,_,errors=complete(Path(tmp),targets,entries,'book',request,validate_reviews,words,sentences)
        self.assertEqual(result,entries);self.assertEqual(request.call_count,2)
        self.assertEqual(errors[0]['policy'],'verified_individual_sources_retained')

    def test_missing_or_foreign_source_never_confirms_the_comparison(self):
        for evidence in [[dict(source='1',sentences=[0])],[dict(source='1',sentences=[0]),dict(source='3',sentences=[0])],[dict(source='1',sentences=[0]),dict(source='2',sentences=[1])]]:
            targets,entries,row=self.fixture();row['evidence']=evidence
            request=Mock(return_value=(dict(reviews=[row]),dict(requests=1,cached=0,seconds=0)))
            with tempfile.TemporaryDirectory() as tmp:
                result,_,errors=complete(Path(tmp),targets,entries,'book',request,validate_reviews,words,sentences)
            self.assertTrue(errors);self.assertEqual(result[-1]['status'],'needs_review')


if __name__=='__main__':unittest.main()
