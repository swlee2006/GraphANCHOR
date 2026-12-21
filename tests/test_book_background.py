"""Independent retrieval, original source provenance, preflight and cover identities."""
import sys,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import fitz
from learning_library import LearningLibrary
from book_background import database_for_book,aggregate,review_book
from book_relevance import inspect
from textbook_requirement_retrieval import connect,search
from book_palette import palette

def pdf(path,text,color=(.1,.3,.7)):
    with fitz.open() as doc:
        page=doc.new_page();page.draw_rect(fitz.Rect(0,0,595,90),color=color,fill=color)
        page.insert_textbox(fitz.Rect(40,130,550,700),text,fontsize=12);doc.save(path)
    return path

class IndependentBooksTests(unittest.TestCase):
    def test_distractor_cannot_displace_original_book_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=LearningLibrary(root)
            a=lib.register(pdf(root/'a.pdf','Complementary nucleotide base pairing allows RNA strands to bind to complementary DNA sequences.'),'a.pdf','Biology')
            before=database_for_book(lib,a)
            with connect(before) as con:expected=search(con,'complementary DNA','body',2)
            b=lib.register(pdf(root/'b.pdf','Complementary complementary DNA DNA DNA sequences is an intentionally competing search example in another textbook.'),'b.pdf','Distractor')
            database_for_book(lib,b)
            with connect(database_for_book(lib,a)) as con:actual=search(con,'complementary DNA','body',2)
            self.assertTrue(expected);self.assertEqual(expected,actual)
    def test_preflight_is_model_free_and_unconfirmed_is_not_absence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=LearningLibrary(root)
            book=lib.register(pdf(root/'b.pdf','Newtonian mechanics explains the acceleration of a body subject to a net force and its mass.'),'b.pdf','Physics')
            paper=pdf(root/'p.pdf','Complementary RNA DNA sequences hybridize through nucleotide base pairing. Complementary RNA DNA sequences show recognition.')
            with patch('prepared_background.call',side_effect=AssertionError('No model calls')):
                result=inspect(lib,paper,[book['id']])
            self.assertEqual(result['llm_requests'],0);self.assertEqual(result['books'][0]['state'],'unconfirmed')
            self.assertIn('no automatic book rejection',result['policy'])
    def test_shared_question_retains_both_book_answers_and_original_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'inputs').mkdir();pdf(run/'inputs/textbook.pdf','A combined input with fixed identity and source metadata for reviewed evidence.')
            books=[dict(id='a'*64,title='One',offset=0,color='#123456'),dict(id='b'*64,title='Two',offset=100,color='#654321')]
            def report(book):
                r=dict(id=book['id'][:16]+':q',question_id='q',target='t',status='partial',intent='how',knowledge_type='mechanism',source=dict(source='base',pdf_page=3,quote='Exact source quote'))
                return dict(requirements=[r],counts={},book_id=book['id'])
            originals=[report(b) for b in books]
            result=aggregate(run,books,[],originals,'plan',[])
            self.assertEqual(len(result['requirements']),2)
            self.assertEqual({r['question_id'] for r in result['requirements']},{'q'})
            self.assertEqual([r['source']['pdf_page'] for r in result['requirements']],[3,103])
            self.assertEqual([r['source']['textbook']['page'] for r in result['requirements']],[3,3])
            self.assertEqual(originals[1]['requirements'][0]['source']['pdf_page'],3)
    def test_prior_foundation_survives_new_search_without_double_page_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'inputs').mkdir()
            pdf(run/'inputs/textbook.pdf','Combined immutable document with exact source identity.')
            book=dict(id='a'*64,title='One',offset=100,color='#123456')
            old=dict(id='old',question_id='old',target='t',question='Old question',status='partial',intent='how',knowledge_type='mechanism',
                     priority='foundation',source=dict(source='base',pdf_page=3,quote='Exact source quote'))
            new=dict(old,id='new',question_id='new',question='New question',priority='initial')
            aggregate(run,[book],[dict(id='t')],[dict(requirements=[old],counts={})],'p',[])
            result=aggregate(run,[book],[dict(id='t')],[dict(requirements=[new],counts={})],'p',[])
            self.assertEqual({r['id'] for r in result['requirements']},{'old','new'})
            self.assertEqual([r['source']['pdf_page'] for r in result['requirements']],[103,103])
            self.assertEqual(result['retained_prior_foundations'],1)

    def test_failed_book_cannot_erase_completed_book(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/'inputs').mkdir();pdf(run/'inputs/textbook.pdf','Combined immutable source document for an explicit partial analysis condition.')
            books=[dict(id='a'*64,title='One',offset=0),dict(id='b'*64,title='Two',offset=1)]
            good=dict(requirements=[],counts={});failed=dict(status='failed',error_type='TimeoutError')
            value=aggregate(run,books,[],[good,failed],'plan',[])
            self.assertFalse(value['sharing_completed']);self.assertEqual(value['book_states'][0]['status'],'reviewed');self.assertEqual(value['book_states'][1]['status'],'failed')
    def test_cover_hue_is_stable_and_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=pdf(root/'a.pdf','Blue cover',(.1,.2,.8));b=pdf(root/'b.pdf','Red cover',(.8,.1,.1))
            self.assertEqual(palette(a),palette(a));self.assertNotEqual(palette(a)['color'],palette(b)['color']);self.assertEqual(palette(a)['color_origin'],'pdf_cover')
    def test_legacy_book_get_has_display_color_without_changing_saved_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=LearningLibrary(root);book=lib.register(pdf(root/'b.pdf','Legacy local source'),'b.pdf')
            path=lib.books/book['id']/'book.json';value=json.loads(path.read_text());value.pop('color');path.write_text(json.dumps(value));before=path.read_bytes()
            self.assertRegex(lib.get(book['id'])['color'],r'^#[0-9a-f]{6}$');self.assertEqual(path.read_bytes(),before)

if __name__=='__main__':unittest.main()

class PreflightApiTests(unittest.TestCase):
    def test_preflight_returns_source_bound_hints_without_submitting_analysis(self):
        from fastapi.testclient import TestClient
        from demo_api import create_app
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=LearningLibrary(root);book=lib.register(pdf(root/'b.pdf','Complementary nucleotide base pairing supports DNA molecular recognition and RNA binding.'),'b.pdf')
            paper=pdf(root/'p.pdf','Complementary nucleotide base pairing is a foundation of DNA molecular recognition. Complementary nucleotide pairing supports RNA binding.')
            with patch('prepared_background.call',side_effect=AssertionError('No inference')):
                with TestClient(create_app(root)) as client:
                    result=client.post('/api/library/relevance',data={'library_books':json.dumps([book['id']])},files={'paper':('paper.pdf',paper.read_bytes(),'application/pdf')})
                    self.assertEqual(result.status_code,200,result.text);value=result.json()
                    self.assertEqual(value['llm_requests'],0);self.assertEqual(value['books'][0]['book_id'],book['id'])
                    self.assertTrue((root/'_preflight'/value['preflight_id']/'report.json').is_file())
                    self.assertEqual(list(root.glob('*/job.json')),[])

class StageCallbackTests(unittest.TestCase):
    def test_stage_logger_need_not_return_action_result(self):
        from book_background import execute
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=LearningLibrary(root);book=lib.register(pdf(root/'b.pdf','A textbook source document for independent book analysis.'),'b.pdf')
            run=root/'run';lib.compose(run,[book['id']]);pdf(run/'inputs/paper.pdf','A source paper for a controlled stage callback test.');(run/'inputs/book_relevance.json').write_text('{}')
            def stage(name,action):action()  # CLI loggers may deliberately return None.
            with patch('prepared_background.initial_targets',return_value=([],{})),patch('book_background.plan_questions',return_value=([],[],'key')),patch('book_background.review_book',return_value=dict(requirements=[],counts={})):
                value=execute(run,stage)
            self.assertEqual(value['books'][0]['status'],'reviewed')

class RelevanceQueryTests(unittest.TestCase):
    def test_queries_keep_real_adjacency_and_skip_generic_short(self):
        from book_relevance import paper_queries
        with tempfile.TemporaryDirectory() as tmp:
            p=pdf(Path(tmp)/'p.pdf','Type II systems use short guides. Type II systems use short guides. Nucleic acid recognition involves nucleic acid sequences. Nucleic acid recognition controls DNA cleavage.')
            queries=paper_queries(p)
            self.assertNotIn('type systems',queries);self.assertNotIn('short',queries);self.assertIn('nucleic acid',queries)

class PaletteContrastTests(unittest.TestCase):
    def test_cover_identity_works_as_small_text_on_white(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pdf(Path(tmp)/'green.pdf','Green textbook',(.2,.8,.1));color=palette(p)['color']
            rgb=[int(color[i:i+2],16)/255 for i in [1,3,5]]
            lin=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
            ratio=1.05/(sum(a*b for a,b in zip(lin,[.2126,.7152,.0722]))+.05)
            self.assertGreaterEqual(ratio,4.5)

class PrecisionProjectionTests(unittest.TestCase):
    def test_independent_book_results_keep_final_precision_filter(self):
        from prepared_background import read_prepared
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);path=run/'analysis/independent_background/report.json';path.parent.mkdir(parents=True);path.write_text('{}')
            scope=run/'analysis/background_explanation_precision/report.json';scope.parent.mkdir(parents=True);scope.write_text('{}')
            row=dict(id='q',book_id='a',intent='how',knowledge_type='mechanism',status='partial')
            value=dict(requirements=[row],book_states=[dict(book_id='a',status='reviewed')])
            with patch('book_background.read',return_value=value),patch('background_explanation_precision.apply',return_value=[dict(row,status='needs_review')]) as apply:
                actual=read_prepared(run);self.assertEqual(actual['book_states'][0]['counts']['partial'],0);apply.assert_called_once()
            with patch('book_background.read',return_value=value),patch('background_explanation_precision.apply') as apply:
                read_prepared(run,include_precision=False);apply.assert_not_called()
