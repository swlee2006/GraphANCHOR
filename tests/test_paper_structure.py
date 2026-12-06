import sys
from pathlib import Path
import unittest
import tempfile
import fitz
import json
import hashlib
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from topdown_paragraphs import choose,orientation
from proposition_highlights import rank_highlights

class StructureFlowTests(unittest.TestCase):
    def test_reviewed_merges_preserve_all_original_block_text_and_metadata_is_not_a_heading(self):
        import paper_structure
        from run_demo_pipeline import extract_blocks
        with tempfile.TemporaryDirectory() as folder:
            pdf=Path(folder)/'source.pdf'
            with fitz.open() as doc:
                page=doc.new_page()
                page.insert_text((40,40),'Known Source Title',fontsize=18)
                page.insert_text((40,90),'We conducted a randomized controlled',fontsize=11)
                page.insert_text((40,125),'trial with a delayed memory test and carefully preserved experimental conditions.',fontsize=11)
                page.insert_text((40,170),'PUBLISHER HEADER',fontsize=18)
                doc.save(pdf)
            blocks=extract_blocks(pdf)[0]
            a=next(b for b in blocks if b['text'].startswith('We conducted'))
            b=next(b for b in blocks if b['text'].startswith('trial with'))
            header=next(b for b in blocks if b['text']=='PUBLISHER HEADER')
            overrides=Path(folder)/'overrides.json'
            overrides.write_text(json.dumps({hashlib.sha256(pdf.read_bytes()).hexdigest():dict(title='Known Source Title',paragraph_merges=[[a['unit_id'],b['unit_id']]],unit_roles={header['unit_id']:'metadata'})}))
            with patch.object(paper_structure,'OVERRIDES',overrides):result=paper_structure.structure_paper(pdf,blocks)
            merged=next(b for b in result['paragraphs'] if b['unit_id']==a['unit_id'])
            self.assertEqual(merged['text'],a['text']+' '+b['text'])
            self.assertEqual(merged['source_unit_ids'],[a['unit_id'],b['unit_id']])
            self.assertNotIn(b['unit_id'],{b['unit_id'] for b in result['paragraphs']})
            self.assertNotIn('PUBLISHER HEADER',[h['title'] for h in result['headings']])

    def test_unlabelled_smaller_type_wide_abstract_and_roman_headings(self):
        from run_demo_pipeline import extract_blocks
        from paper_structure import structure_paper
        with tempfile.TemporaryDirectory() as folder:
            pdf=Path(folder)/"paper.pdf"
            with fitz.open() as doc:
                page=doc.new_page(width=612,height=792)
                page.insert_text((60,45),"Observation of Scientific Signals from a Binary System",fontsize=12.5)
                page.insert_text((60,70),"A. Author and B. Author",fontsize=10.5)
                page.insert_textbox(fitz.Rect(60,90,550,200),"The detectors observed a transient signal and the analysis measured its amplitude and frequency. "*8,fontsize=9.5)
                page.insert_text((60,230),"I. INTRODUCTION",fontsize=10.5)
                page.insert_textbox(fitz.Rect(60,250,295,600),"Scientific observations provide evidence about the source and require careful analysis of measurements. "*6,fontsize=10.5)
                page.insert_textbox(fitz.Rect(320,250,550,600),"Measurements require instruments and models of uncertainty to compare theoretical expectations with data. "*6,fontsize=10.5)
                doc.save(pdf)
            result=structure_paper(pdf,extract_blocks(pdf)[0])
            self.assertTrue(result["title"].startswith("Observation of Scientific"))
            self.assertTrue(result["abstract"]["text"])
            self.assertIn("abstract",{b["section_role"] for b in result["paragraphs"]})
            self.assertIn("I. INTRODUCTION",[r["title"] for r in result["headings"]])

    def test_abstract_is_retained_before_more_similar_body(self):
        blocks=[dict(unit_id="title",text="Memory retrieval "*8,section_role="title"),
            dict(unit_id="abstract",text="Participants recalled studied information after a delay and were compared under controlled study conditions.",section_role="abstract"),
            dict(unit_id="body",text="Memory retrieval "*20,section_role="body"),
            dict(unit_id="refs",text="Memory retrieval "*20,section_role="references")]
        selected,audit=choose(blocks,{"focus_concepts":["memory","retrieval"]},2)
        self.assertEqual(selected[0]["unit_id"],"abstract")
        self.assertEqual(audit["selected_abstracts"],1)
        self.assertEqual({r["unit_id"] for r in selected},{"abstract","body"})

    def test_title_is_not_first_body_paragraph(self):
        focus=orientation([dict(text="Unrelated content comes first",section_role="body"),dict(text="Retrieval and memory",section_role="title")],{"text":"Memory retrieval benefits retention."})
        self.assertEqual(focus["title_candidate"],"Retrieval and memory")
        self.assertGreater(focus["weights"]["abstract"],focus["weights"]["heading"])

    def test_abstract_bonus_not_a_replacement_for_claim_evidence(self):
        rows=[dict(proposition_id=str(i),source="paper",pdf_page=1,quote="Memory retrieval is effective "+str(i),concept_ids=["memory"],section_role=role) for i,role in enumerate(["body","abstract"])]
        ranked=rank_highlights(rows)["sources"]["paper"]
        self.assertEqual(ranked[0]["proposition_id"],"1")
        self.assertEqual(rows[1]["quote"],ranked[0]["quote"])

if __name__=="__main__":unittest.main()
