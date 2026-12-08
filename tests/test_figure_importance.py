"""Figures change selection relevance without treating a callout as novelty proof."""
from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import fitz
from figure_importance import extract_figure_evidence
from proposition_highlights import rank_highlights,rank_for_views
from concept_event_projection import project_concepts

def event(eid, source):
    return dict(event_id=eid,proposition_id=eid,source=source,display_eligible=True,
        reporting_event=False,ranking_score=1,quote='RNA binds DNA.',
        predicate=dict(text='binds',lemma='bind',start=4,end=9),modifiers={},
        arguments=[dict(role='ARG0',concept_ids=['rna'],text='RNA',start=0,end=3),
                   dict(role='ARG1',concept_ids=['dna'],text='DNA',start=10,end=13)])


def data(events,paper_ids):
    return dict(events=events,concepts=[dict(concept_id=c,label=c,sources=['paper'],core_node_ids=[]) for c in ['rna','dna']],
        relations=[],manifest={},explanation_plan=dict(paper_event_ids=paper_ids,candidates={},limitations=[]))



def row(id,text,concepts=None,source='paper'):
    return dict(proposition_id=id,source=source,pdf_page=1,quote=text,concept_ids=concepts or [id],atomicity='model_semantic_claim_group')


class FigureImportanceTests(unittest.TestCase):
    def fixture(self):
        rows=[row('headline','A programmable nuclease improves DNA editing.',['editing']),row('result','A seed motif controls recognition of the target sequence.',['seed']),row('background','DNA stores inherited genetic information.',['dna']),row('mention','See Fig. 1 for further details.',['dna']),row('method','We incubated DNA in buffer for ten minutes.',['dna'])]
        abstract=dict(text=rows[0]['quote'],basis='synthetic_abstract')
        context=dict(status='available',evidence=[dict(id='figure_1:caption',figure_ids=['figure_1'],kind='caption_claim',text=rows[1]['quote'],strength=1.0,pdf_page=2),dict(id='method',figure_ids=['figure_1'],kind='body_reference',text=rows[-1]['quote'],strength=.2,pdf_page=2)],types_by_proposition={'method':['procedure']})
        return rows,abstract,context

    def test_figure_result_rises_but_mention_and_setup_do_not(self):
        rows,abstract,context=self.fixture();before=rank_highlights(rows,abstract=abstract);after=rank_highlights(rows,abstract=abstract,figure_context=context)
        self.assertNotIn('result',[r['proposition_id'] for r in before['sources']['paper'][:2]])
        self.assertIn('result',[r['proposition_id'] for r in after['sources']['paper'][:2]])
        scores={r['proposition_id']:r for r in after['sources']['paper']}
        self.assertEqual(scores['mention']['figure_relevance']['score'],0)
        self.assertLess(scores['method']['figure_relevance']['score'],scores['result']['figure_relevance']['score'])
        self.assertEqual(after['weights']['figure_relevance'],.35)
        self.assertEqual(scores['result']['figure_relevance']['evidence'][0]['id'],'figure_1:caption')

    def test_no_figures_preserves_existing_ranking_and_base_is_independent(self):
        rows,abstract,context=self.fixture();rows += [row('b1','A baseline definition.',['common'],'base'),row('b2','Another baseline definition.',['common'],'base')]
        old=rank_highlights(rows,abstract=abstract)
        self.assertEqual(rank_highlights(rows,abstract=abstract,figure_context=dict(status='unavailable',evidence=[]))['sources'],old['sources'])
        new=rank_highlights(rows,abstract=abstract,figure_context=context)
        self.assertEqual(new['sources']['base'],old['sources']['base'])

    def test_selection_is_deterministic_when_input_order_changes(self):
        rows,abstract,context=self.fixture()
        first=rank_highlights(rows,abstract=abstract,figure_context=context)
        second=rank_highlights(list(reversed(rows)),abstract=abstract,figure_context=context)
        self.assertEqual([r['proposition_id'] for r in first['sources']['paper']],[r['proposition_id'] for r in second['sources']['paper']])

    def test_map_and_pdf_use_the_same_figure_weighted_prefix(self):
        es=[event('p'+str(i),'paper') for i in range(4)]
        for i,e in enumerate(es):e['quote']='Unique source claim '+str(i)
        result=data(es,paper_ids=[e['event_id'] for e in es]);props=[row(e['proposition_id'],e['quote'],['shared']) for e in es]
        context=dict(status='available',evidence=[dict(id='f:caption',figure_ids=['figure_1'],kind='caption_claim',text=es[-1]['quote'],strength=1,pdf_page=1)])
        ranking=rank_for_views(props,result,dict(text=es[0]['quote']),figure_context=context)
        view=project_concepts(result,limit=2,ranking=ranking)
        self.assertEqual([c['proposition_id'] for c in view['claims']],[r['proposition_id'] for r in ranking['sources']['paper'][:2]])

    def test_supplement_reference_is_not_used_as_main_figure_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'paper.pdf'
            with fitz.open() as doc:
                page=doc.new_page();page.insert_textbox(fitz.Rect(40,80,560,250),'The main result depends on target sequence recognition in the test system. A metabolite increase was observed only in supplementary validation assays (Supplementary Fig. 2).',fontsize=11)
                page.insert_textbox(fitz.Rect(40,400,560,550),'Fig. 2. Target sequence recognition determines cleavage efficiency. The main experiment compares target variants and controls.',fontsize=11);doc.save(path)
            value=extract_figure_evidence(path)
            self.assertFalse(any(e['kind']=='body_result' and 'metabolite' in e['text'] for e in value['evidence']))

    def test_reviewed_structural_abstract_is_used_when_direct_locator_fails(self):
        rows,_,context=self.fixture();context['abstract']=dict(text=rows[0]['quote'],basis='reviewed_pdf_abstract')
        result=rank_for_views(rows,abstract=dict(text='',basis='unavailable'),figure_context=context)
        self.assertEqual(result['abstract']['basis'],'reviewed_pdf_abstract')

if __name__=='__main__':unittest.main()
