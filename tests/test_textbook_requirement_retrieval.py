import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import fitz

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from textbook_requirement_retrieval import build_index,connect,search,retrieve,select_passages,source_signature,augment,enrich_candidates,assemble_passages
from stable_qwen import atomic_json
from kg_bundle import digest


class RetrievalTests(unittest.TestCase):
    def test_all_textbook_D_is_searchable_without_forcing_old_candidates(self):
        def unit(id,quote,types):return dict(id=id,source='base',quote=quote,types=types,frames=[])
        units={u['id']:u for u in [unit('prior','Cas9 is a protein.',['definition']),
            unit('new','Complementary bases pair through hydrogen bonds.',['mechanism'])]}
        plan=dict(goals=[dict(requirements=[dict(id='need',category='mechanism',focus=['Cas9 cleavage'],candidates=[])])])
        info=dict(queries=[dict(id='need',query='How do complementary bases pair?',concepts=['complementary bases','hydrogen bonds'])],
            retained_prior_candidates={'need':['prior']},unit_requirements={},index={},coverage={})
        with patch('background_requirements.units_from_D',return_value=units):
            result=enrich_candidates(plan,dict(textbook_retrieval=info))
        candidates=result['goals'][0]['requirements'][0]['candidates']
        self.assertEqual(candidates[0]['unit']['id'],'new')
        self.assertNotIn('acceptance_status',candidates[0])

    def fixture(self,root):
        pdf=root/"book.pdf";catalog=root/"catalog";catalog.mkdir()
        with fitz.open() as doc:
            for text in ["Memory retrieval is the process of accessing stored information. Recall retrieves information without external cues.",
                         "Personality testing uses projective tests and instruments to assess personality traits and individual differences.",
                         "Index"]:
                p=doc.new_page();p.insert_textbox(fitz.Rect(60,90,500,400),text)
            doc.save(pdf)
        atomic_json(catalog/"catalog_manifest.json",dict(pdf_sha256=digest(pdf),regions=dict(index=[3,3])))
        rows={"outline_sections":[dict(section_id="s1",level=1,title="Memory",start_pdf_page=1,end_pdf_page=1)],
              "concept_dictionary":[dict(concept_id="c1",label="Recall",definitions=["Retrieving memory without cues"],references=[dict(pdf_page=1)])],
              "glossary_entries":[dict(glossary_id="g1",label="Recall",definition="Retrieving memory without cues",source_pdf_page=1)]}
        for name,values in rows.items():(catalog/(name+".jsonl")).write_text("\n".join(json.dumps(v) for v in values),encoding="utf-8")
        return pdf,catalog

    def test_global_sparse_search_and_publisher_metadata_share_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);pdf,catalog=self.fixture(root)
            database=build_index(pdf,catalog,root/"cache")
            with connect(database) as con:
                hits=search(con,"memory retrieval recall","body")
                self.assertEqual(hits[0]["page"],1)
                self.assertEqual(search(con,"projective personality","body")[0]["page"],2)
            self.assertEqual(build_index(pdf,catalog,root/"cache"),database)
            query=dict(id="need1",query="What does recall mean in memory retrieval?",concepts=["recall","memory retrieval"],context="memory learning")
            hits=retrieve(database,[query])[0]
            self.assertEqual(hits["candidates"][0]["page"],1)
            self.assertIn("global_body",hits["candidates"][0]["channels"])
            self.assertEqual(hits["glossary"][0]["extra"]["label"],"Recall")

    def test_budget_diversifies_goals_without_cross_query_score_calibration(self):
        plan=dict(goals=[dict(requirements=[dict(id="a",category="mechanism")]),dict(requirements=[dict(id="b",category="mechanism")])])
        hits=[dict(id=n,candidates=[dict(id=n+str(i),rrf=score-i) for i in range(4)],glossary=[]) for n,score in [("a",100),("b",1)]]
        selected,_=select_passages(plan,hits,2)
        self.assertEqual({r["id"][0] for r in selected},{"a","b"})

    def test_index_pages_are_searched_even_if_global_body_top_k_misses_them(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);pdf,catalog=self.fixture(root);database=build_index(pdf,catalog,root/'cache')
            def sparse(con,query,kind,limit=30):return [] if kind=='body' else search(con,query,kind,limit)
            query=dict(id='n',query='What is recall?',concepts=['recall'],context='memory')
            with patch('textbook_requirement_retrieval.search',side_effect=sparse):
                old=retrieve(database,[query])[0];new=retrieve(database,[query],wide=True)[0]
            self.assertFalse(old['candidates'])
            self.assertTrue(new['candidates'])
            self.assertEqual(new['candidates'][0]['page'],1)
            self.assertIn('index_pages_direct',new['candidates'][0]['channels'])

    def test_wider_budget_keeps_index_and_global_routes_and_skips_known_text(self):
        plan=dict(goals=[dict(requirements=[dict(id='n',category='mechanism')])])
        rows=[dict(id='global',channels=['global_body']),dict(id='indexed',channels=['index_pages_direct']),dict(id='known',channels=['index_pages_direct'])]
        hits=[dict(id='n',candidates=rows,glossary=[])]
        chosen,_=select_passages(plan,hits,wide=True,exclude_body_ids={'known'})
        self.assertEqual([r['id'] for r in chosen],['indexed','global'])

    def test_open_sentence_continuation_preserves_source_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'index.sqlite3'
            with connect(path) as con:
                con.execute('CREATE TABLE docs(id TEXT,kind TEXT,text TEXT,heading TEXT,page INTEGER,extra TEXT)')
                for id,text,heading,block in [('a','A memory trace is','Memory',1),('b','strengthened through repeated retrieval.','Memory',2),('c','This is another section.','Learning',3)]:
                    con.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)',(id,'body',text,heading,1,json.dumps(dict(block_ids=[block]))))
                con.commit();rows=[dict(r,extra=json.loads(r['extra'])) for r in con.execute('SELECT * FROM docs')]
            assembled=assemble_passages(path,rows)
            self.assertEqual(assembled[0]['text'],'A memory trace is strengthened through repeated retrieval.')
            self.assertEqual(assembled[0]['extra']['source_unit_ids'],['a','b'])
            self.assertEqual(assembled[0]['extra']['block_ids'],[1,2])
            self.assertEqual(len(assembled),2)

    def test_signature_ignores_view_eligibility_not_scientific_content(self):
        result=dict(events=[dict(event_id="e",quote="source text",display_eligible=True)],concepts=[])
        sig=source_signature(result);result["events"][0]["display_eligible"]=False
        self.assertEqual(sig,source_signature(result))
        result["events"][0]["quote"]="changed source"
        self.assertNotEqual(sig,source_signature(result))

    def test_overlay_is_source_bound_and_does_not_overwrite_original_events(self):
        with tempfile.TemporaryDirectory() as folder:
            analysis=Path(folder)/"analysis";overlay_folder=analysis/"supplement";overlay_folder.mkdir(parents=True)
            result=dict(events=[dict(event_id="original",quote="paper")],concepts=[],manifest={})
            overlay=dict(events=[dict(event_id="new",quote="textbook")],concepts=[],retrieval=dict(coverage={}))
            atomic_json(overlay_folder/"overlay.json",overlay)
            atomic_json(analysis/"textbook_retrieval_current.json",dict(directory="supplement",base_signature=source_signature(result),overlay_sha256=digest(overlay_folder/"overlay.json")))
            updated=augment(result,analysis)
            self.assertEqual(len(result["events"]),1)
            self.assertEqual(len(updated["events"]),2)
            result["events"][0]["quote"]="different source"
            self.assertIs(augment(result,analysis),result)


if __name__=="__main__":unittest.main()
