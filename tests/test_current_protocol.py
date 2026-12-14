import json
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))

class CurrentProtocolTests(unittest.TestCase):
    def test_wrong_uploaded_book_cannot_use_an_existing_catalog(self):
        from run_textbook_requirement_retrieval import find_catalog
        with tempfile.TemporaryDirectory() as folder:
            run=Path(folder);(run/'inputs').mkdir();(run/'inputs/textbook.pdf').write_bytes(b'new book')
            bundle=run/'analysis/bundle';bundle.mkdir(parents=True)
            from kg_bundle import digest
            (bundle/'run_manifest.json').write_text(json.dumps(dict(metadata=dict(textbook_sha256=digest(run/'inputs/textbook.pdf')))))
            catalog=run/'analysis/document_background/catalog';catalog.mkdir(parents=True)
            (catalog/'catalog_manifest.json').write_text(json.dumps(dict(pdf_sha256='different book')))
            with self.assertRaises(ValueError):find_catalog(run)

    def test_missing_book_is_an_error_not_a_global_fallback(self):
        from run_textbook_requirement_retrieval import find_catalog
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileNotFoundError):find_catalog(Path(folder))

    def test_cache_off_really_calls_the_backend_twice_and_preserves_first(self):
        from prepared_background import call
        async def respond(*args,**kwargs):return dict(raw='{"ok":true}',finish_reason='stop',served_model='test-model')
        with tempfile.TemporaryDirectory() as folder:
            run=Path(folder);analysis=run/'analysis';analysis.mkdir()
            (analysis/'execution_protocol.json').write_text(json.dumps(dict(cache_policy='off',model='test-model')))
            with patch.dict('os.environ',dict(OPENAI_MODEL='test-model')),patch('background_claim_relations.request_stream',side_effect=respond) as backend:
                for i in range(2):self.assertTrue(call(analysis/'stage','same','prompt',{},64)[0]['ok'])
                self.assertEqual(backend.call_count,2)
            self.assertEqual(len(list((analysis/'stage/prior_requests').glob('*.json'))),1)
            saved=json.loads(next((analysis/'stage/requests').glob('*.json')).read_text())
            self.assertEqual(saved['execution']['cache_policy'],'off')
            self.assertEqual(saved['execution']['model'],'test-model')

    def test_exact_cache_rejects_other_served_model(self):
        from prepared_background import call
        async def respond(*args,**kwargs):return dict(raw='{}',finish_reason='stop',served_model='wrong')
        with tempfile.TemporaryDirectory() as folder,patch.dict('os.environ',dict(OPENAI_MODEL='test-model')),patch('background_claim_relations.request_stream',side_effect=respond):
            with self.assertRaises(ValueError):call(Path(folder),'stage','prompt',{},64)

    def test_split_is_contiguous_nonoverlapping_and_source_complete(self):
        from extraction_recovery import split_record
        tokens=['A']*210
        parts=split_record(dict(id='p',tokens=tokens,text=' '.join(tokens)))
        self.assertEqual([t for p in parts for t in p['record']['tokens']],tokens)
        self.assertTrue(all(a['end']==b['start'] for a,b in zip(parts,parts[1:])))
        self.assertTrue(all(p['end']-p['start']<=96 for p in parts))

    def test_failed_split_never_becomes_full_paragraph_success(self):
        from extraction_recovery import recover
        with tempfile.TemporaryDirectory() as folder:
            value,report=recover(dict(id='p',source='paper',tokens=['A']*120,text='A '*120),folder,lambda messages:dict(raw='{}',finish_reason='stop'))
            self.assertIsNone(value);self.assertFalse(report['complete']);self.assertEqual(report['valid_parts'],0)
            self.assertTrue(list(Path(folder).rglob('*.repair.request.json')))

    def test_split_merge_remaps_tokens_and_event_indices(self):
        from extraction_recovery import merge_predictions
        event=dict(predicate=[1,2],participants=[dict(role='actor',span=[0,1],event=None)],qualifiers=[],types=[],type_scopes=[])
        value=merge_predictions([dict(start=0,prediction=dict(events=[event])),dict(start=3,prediction=dict(events=[event]))],['A','acts','.','B','acts','.'])
        self.assertEqual(value['events'][1]['predicate'],[4,5])
        self.assertEqual(value['events'][1]['participants'][0]['span'],[3,4])

    def test_bad_type_mapping_is_withheld_without_changing_scientific_spans(self):
        from extraction_validation import validate_with_uncertainty
        from copy import deepcopy
        event=dict(predicate=[1,2],participants=[dict(role='actor',span=[0,1],event=None)],qualifiers=[],
                   types=['property'],type_scopes=[dict(type='property',status='resolved',about=[9],reference=[],outcome=[])])
        original=deepcopy(event)
        value,audit=validate_with_uncertainty(dict(events=[event]),['A','acts','.'])
        fixed=value['events'][0]
        self.assertEqual(fixed['predicate'],original['predicate'])
        self.assertEqual(fixed['participants'],original['participants'])
        self.assertEqual(fixed['qualifiers'],original['qualifiers'])
        self.assertEqual(fixed['type_scopes'][0]['status'],'unclear')
        self.assertEqual(fixed['type_scopes'][0]['about'],[])
        self.assertEqual(event,original);self.assertEqual(len(audit),1)

    def test_invalid_source_span_remains_an_error_even_with_uncertain_types(self):
        from extraction_validation import validate_with_uncertainty
        event=dict(predicate=[99,100],participants=[dict(role='actor',span=[0,1],event=None)],qualifiers=[],
                   types=['property'],type_scopes=[dict(type='property',status='resolved',about=[9],reference=[],outcome=[])])
        with self.assertRaises(ValueError):validate_with_uncertainty(dict(events=[event]),['A','acts','.'])

    def test_unknown_type_label_is_not_repaired_into_a_fact(self):
        from extraction_validation import validate_with_uncertainty
        event=dict(predicate=[1,2],participants=[dict(role='actor',span=[0,1],event=None)],qualifiers=[],
                   types=['property'],type_scopes=[dict(type='invented',status='resolved',about=[9],reference=[],outcome=[])])
        with self.assertRaises(ValueError):validate_with_uncertainty(dict(events=[event]),['A','acts','.'])

    def test_table_cell_keeps_real_row_label_and_exact_quote(self):
        import fitz
        from table_passages import cells_on_page
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);pdf=root/'book.pdf'
            with fitz.open() as doc:
                page=doc.new_page(width=650,height=600)
                for x in [40,160,600]:page.draw_line((x,80),(x,260))
                for y in [80,160,260]:page.draw_line((40,y),(600,y))
                page.insert_textbox(fitz.Rect(45,90,155,150),'Missense',fontsize=11)
                page.insert_textbox(fitz.Rect(170,90,590,150),'A change replaces one amino acid with another and can alter the function of a protein.',fontsize=11)
                page.insert_textbox(fitz.Rect(45,175,155,250),'Nonsense',fontsize=11)
                page.insert_textbox(fitz.Rect(170,175,590,250),'A change introduces a stop codon and can produce a shorter protein with an altered function.',fontsize=11)
                doc.save(pdf)
            cells=cells_on_page(pdf,1,root/'cache')
            self.assertTrue(cells)
            self.assertIn('Missense',[c['row_label'] for c in cells])
            self.assertTrue(all(c['page']==1 and c['extra']['source']=='publisher_table_cell' for c in cells))

if __name__=='__main__':unittest.main()
