import argparse,json,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import fitz
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from learning_library import LearningLibrary,ensure_catalog,source_book,describe_sources
from textbook_requirement_retrieval import build_index,connect,search
from demo_api import create_app
from fastapi.testclient import TestClient

def pdf(path,text,pages=2):
    with fitz.open() as doc:
        for i in range(pages):
            page=doc.new_page();page.insert_textbox(fitz.Rect(50,50,550,700),text+' Page '+str(i+1),fontsize=12)
        doc.save(path)
    return Path(path)

class LibraryTests(unittest.TestCase):
    def test_publisher_answer_appendix_is_not_mislabeled_as_last_chapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=pdf(root/'a.pdf','Complementary DNA base pairing supports molecular recognition in biological systems.')
            with fitz.open(path) as doc:
                doc.set_toc([[1,'Molecular Biology',1],[1,'Appendix A Answers',2]])
                doc.save(root/'toc.pdf')
            lib=LearningLibrary(root);book=lib.register(root/'toc.pdf','toc.pdf','Biology');run=root/'run';lib.compose(run,[book['id']]);ensure_catalog(run)
            cat=run/'analysis/document_background/catalog'
            # Reproduce an old incomplete catalog whose final chapter extends
            # across the answer appendix; the source PDF outline is authoritative.
            (cat/'outline_sections.jsonl').write_text(json.dumps(dict(section_id='old',level=1,title='Molecular Biology',start_pdf_page=1,end_pdf_page=2)))
            db=build_index(run/'inputs/textbook.pdf',cat,cat.parent/'requirement_sparse_index')
            with connect(db) as con:rows=search(con,'complementary DNA','body')
            self.assertTrue(rows);self.assertEqual({r['page'] for r in rows},{1})
            shown=describe_sources(run,dict(source='base',pdf_page=2))
            self.assertIn('Appendix A Answers',shown['heading_path'])

    def test_multiple_books_retrieved_and_original_pages_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=LearningLibrary(root)
            a=lib.register(pdf(root/'a.pdf','Alpha folding proteins are stabilized by interactions between amino acid side chains and their surrounding environment.'),'a.pdf','Biology')
            b=lib.register(pdf(root/'b.pdf','Beta mechanics explains acceleration through a net force acting on a body with mass under given conditions.'),'b.pdf','Physics')
            run=root/'run';lib.compose(run,[a['id'],b['id']]);ensure_catalog(run)
            catalog=run/'analysis/document_background/catalog'
            database=build_index(run/'inputs/textbook.pdf',catalog,run/'analysis/index')
            with connect(database) as con:
                left=search(con,'folding proteins','body');right=search(con,'mechanics acceleration','body')
            self.assertTrue(left);self.assertTrue(right);self.assertGreater(right[0]['page'],2)
            origin=source_book(run,right[0]['page']);self.assertEqual(origin['title'],'Physics');self.assertEqual(origin['page'],right[0]['page']-2)
            self.assertEqual(describe_sources(run,{'source':'base','pdf_page':3})['textbook']['page'],1)
            with fitz.open(run/'inputs/textbook.pdf') as doc:
                self.assertIn('mechanics',doc[2].get_text());self.assertEqual(len(doc),4)
            self.assertEqual(len(lib.list()),2)
            old=(run/'inputs/textbook_sources.json').read_bytes()
            lib.register(pdf(root/'c.pdf','Gamma history considers events and evidence in their historical context through primary sources and scholarly interpretation.'),'c.pdf')
            self.assertEqual((run/'inputs/textbook_sources.json').read_bytes(),old)

    def test_identical_pdf_is_one_book_and_titles_are_editable(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=LearningLibrary(tmp);path=pdf(Path(tmp)/'a.pdf','A textbook about structure and function in biological systems and the relationships between components.')
            a=lib.register(path,'a.pdf');b=lib.register(path,'another-name.pdf')
            self.assertEqual(a['id'],b['id']);self.assertTrue(b['already_registered']);self.assertEqual(len(lib.list()),1)
            lib.update(a['id'],'My Biology','Course');self.assertEqual(lib.get(a['id'])['course'],'Course')
            with self.assertRaises(ValueError):lib.pdf('../private')

    def test_api_paper_only_upload_uses_saved_books_without_reupload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=pdf(Path(tmp)/'source.pdf','Scientific principles explain how components interact under specific conditions in this textbook.')
            root=Path(tmp)/'runs'
            with patch('demo_api.pipeline') as pipeline,TestClient(create_app(root,dict(proposition_provider='off',event_provider='srl'))) as client:
                added=client.post('/api/library/books',files={'pdf':('book.pdf',path.read_bytes(),'application/pdf')},data={'title':'My textbook','course':'Course'})
                self.assertEqual(added.status_code,201);book=added.json()
                self.assertEqual(client.get('/api/library/books').json()['books'][0]['title'],'My textbook')
                self.assertEqual(client.get('/api/library/books/'+book['id']+'/cover').status_code,200)
                response=client.post('/api/runs',files={'paper':('paper.pdf',path.read_bytes(),'application/pdf')},data={'library_books':json.dumps([book['id']])})
                self.assertEqual(response.status_code,202,response.text);run=root/response.json()['run_id']
                for _ in range(100):
                    if pipeline.called:break
                    time.sleep(.01)
                self.assertTrue(pipeline.called);self.assertEqual(pipeline.call_args.args[0].textbook.resolve(),(run/'inputs/textbook.pdf').resolve())
                binding=client.get('/api/runs/'+run.name+'/library').json();self.assertEqual(binding['books'][0]['id'],book['id'])
                self.assertEqual(client.post('/api/runs',files={'paper':('p.pdf',path.read_bytes())},data={'library_books':'["../bad"]'}).status_code,422)
                self.assertEqual(client.post('/api/library/books',files={'pdf':('bad.pdf',b'not a pdf')}).status_code,422)
                self.assertEqual(len(client.get('/api/library/books').json()['books']),1)

    def test_legacy_import_is_idempotent_and_does_not_overwrite_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run=root/'649113d8-668e-4d34-a7e6-1a56092f6cea';(run/'inputs').mkdir(parents=True)
            pdf(run/'inputs/textbook.pdf','A real textbook passage that is preserved together with all saved scientific analysis and provenance.')
            (run/'job.json').write_text(json.dumps({'textbook_name':'Biology.pdf'}));(run/'analysis').mkdir();saved=run/'analysis/saved.json';saved.write_text('{"unchanged":true}')
            with TestClient(create_app(root)) as client:
                for _ in range(2):self.assertEqual(client.post('/api/runs/'+run.name+'/library').status_code,201)
                self.assertEqual(len(client.get('/api/library/books').json()['books']),1)
                self.assertEqual(saved.read_text(),'{"unchanged":true}')
                meta=client.get('/api/runs/'+run.name+'/source-page?source=base&page=1').json();self.assertEqual(meta['textbook']['page'],1)


class LibraryContinuationTests(unittest.TestCase):
    def test_collection_cache_is_reused_for_another_paper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);library=LearningLibrary(root)
            a=library.register(pdf(root/'a.pdf','Protein folding requires interactions between amino acid side chains and environmental conditions to stabilize structure.'),'a.pdf','Biology')
            b=library.register(pdf(root/'b.pdf','Forces cause acceleration of objects according to their mass and the net force applied in mechanics.'),'b.pdf','Physics')
            run1=root/'first';library.compose(run1,[a['id'],b['id']]);ensure_catalog(run1)
            cat1=run1/'analysis/document_background/catalog';db1=build_index(run1/'inputs/textbook.pdf',cat1,cat1.parent/'requirement_sparse_index')
            run2=root/'second';library.compose(run2,[a['id'],b['id']])
            with patch('openstax_catalog.build') as parse:
                ensure_catalog(run2);parse.assert_not_called()
            cat2=run2/'analysis/document_background/catalog';db2=build_index(run2/'inputs/textbook.pdf',cat2,cat2.parent/'requirement_sparse_index')
            self.assertEqual((run1/'inputs/textbook.pdf').read_bytes(),(run2/'inputs/textbook.pdf').read_bytes())
            self.assertEqual(db1.read_bytes(),db2.read_bytes())

    def test_archiving_keeps_old_sources_and_can_be_undone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);library=LearningLibrary(root)
            a=library.register(pdf(root/'a.pdf','A learned textbook passage is preserved for checking the source of earlier explanations after the shelf changes.'),'a.pdf','Biology')
            run=root/'original';library.compose(run,[a['id']]);saved=(run/'inputs/textbook.pdf').read_bytes()
            library.update(a['id'],'Biology','Course',True);self.assertEqual(library.list(),[])
            self.assertEqual(source_book(run,1)['title'],'Biology');self.assertEqual((run/'inputs/textbook.pdf').read_bytes(),saved)
            self.assertTrue(library.pdf(a['id']).is_file());self.assertEqual(len(library.list(True)),1)
            library.update(a['id'],'Biology','Course',False);self.assertEqual(len(library.list()),1)

    def test_new_book_analysis_preserves_previous_run_and_tracks_exact_book_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'runs';path=pdf(Path(tmp)/'book.pdf','Initial textbook explains biological structure and the relationships between interacting components in living systems.')
            with patch('demo_api.pipeline') as pipeline,TestClient(create_app(root,dict(proposition_provider='off',event_provider='srl'))) as client:
                first=client.post('/api/library/books',files={'pdf':('first.pdf',path.read_bytes())},data={'title':'First'}).json()
                original=client.post('/api/runs',files={'paper':('paper.pdf',path.read_bytes())},data={'library_books':json.dumps([first['id']])}).json()['run_id']
                saved=(root/original/'inputs/textbook.pdf').read_bytes()
                self.assertTrue(client.post('/api/runs/'+original+'/read-with-library').json()['cached'])
                other=pdf(Path(tmp)/'other.pdf','Second textbook explains memory learning and retrieval through psychological principles and controlled observations.')
                second=client.post('/api/library/books',files={'pdf':('second.pdf',other.read_bytes())},data={'title':'Second'}).json()
                new=client.post('/api/runs/'+original+'/read-with-library');self.assertEqual(new.status_code,202,new.text);new_id=new.json()['run_id'];self.assertNotEqual(new_id,original)
                self.assertEqual((root/original/'inputs/textbook.pdf').read_bytes(),saved)
                binding=client.get('/api/runs/'+new_id+'/library').json();self.assertEqual([b['id'] for b in binding['books']],[first['id'],second['id']])
                page=client.get('/api/runs/'+new_id+'/source-page?source=base&page=3').json();self.assertEqual(page['textbook']['title'],'Second');self.assertEqual(page['textbook']['page'],1)

    def test_paper_cache_lineage_rejects_different_pdf_and_path_escape(self):
        from learning_library import paper_response_seed,inherit_paper_reviews
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=root/'649113d8-668e-4d34-a7e6-1a56092f6cea';new=root/'new'
            (old/'inputs').mkdir(parents=True);(new/'inputs').mkdir(parents=True)
            pdf(old/'inputs/paper.pdf','The unchanged paper should reuse valid source-bound extraction responses when only the textbooks have changed.')
            shutil.copy2(old/'inputs/paper.pdf',new/'inputs/paper.pdf')
            (new/'job.json').write_text(json.dumps({'previous_run':old.name}))
            cache=old/'analysis/events/qwen_requests/none';cache.mkdir(parents=True)
            (old/'analysis/events_current.json').write_text(json.dumps({'directory':'events'}))
            reviews=old/'analysis/paper_content_roles';reviews.mkdir();(reviews/'report.json').write_text('{"source_bound":true}')
            self.assertEqual(paper_response_seed(new),cache.resolve());inherit_paper_reviews(new)
            self.assertEqual((new/'analysis/paper_content_roles/report.json').read_text(),'{"source_bound":true}')
            self.assertFalse((new/'analysis/prepared_background').exists())
            (old/'analysis/events_current.json').write_text(json.dumps({'directory':'../../escape'}));self.assertIsNone(paper_response_seed(new))
            pdf(new/'inputs/different.pdf','A different paper cannot inherit old extraction responses or source-level importance judgments.')
            (new/'inputs/paper.pdf').unlink();(new/'inputs/different.pdf').rename(new/'inputs/paper.pdf');self.assertIsNone(paper_response_seed(new))

if __name__=='__main__':unittest.main()
