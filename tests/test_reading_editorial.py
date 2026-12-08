from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reading_editorial import apply
from stable_qwen import atomic_json,fingerprint

class EditorialTests(unittest.TestCase):
    def test_review_is_exactly_bound_cannot_change_quotes_and_never_promotes(self):
        row=dict(id='r',status='partial',source=dict(quote='An exact source.',pdf_page=2),bridge='An original generated bridge.')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'analysis/reading_foundations/editorial_reviews.json'
            edit=dict(evidence_key=fingerprint(row),reason='The proposed causal relation is not in the source.',status='confirmed',wording=dict(bridge='Only the stated general principle is retained.'))
            atomic_json(path,dict(reviews=[edit]));value=apply(tmp,'reading_foundations',[row])[0]
            self.assertEqual(value['status'],'partial');self.assertEqual(value['source'],row['source'])
            changed=dict(row,source=dict(quote='A changed source.',pdf_page=2))
            self.assertEqual(apply(tmp,'reading_foundations',[changed])[0]['bridge'],row['bridge'])
            edit['wording']['source']='Fabricated source text.';atomic_json(path,dict(reviews=[edit]))
            self.assertEqual(apply(tmp,'reading_foundations',[row])[0]['bridge'],row['bridge'])

    def test_rejected_paper_link_is_not_served_as_a_supporting_sentence(self):
        row=dict(target='t',source=dict(id='s',quote='A proposed supporting sentence.'),explanation='An unsupported statement.')
        with tempfile.TemporaryDirectory() as tmp:
            atomic_json(Path(tmp)/'analysis/paper_support/editorial_reviews.json',dict(reviews=[dict(evidence_key=fingerprint(row),reject=True,reason='This is only a repeated research aim, not supporting evidence.')]))
            self.assertEqual(apply(tmp,'paper_support',[row]),[])
            self.assertEqual(row['source']['quote'],'A proposed supporting sentence.')
            atomic_json(Path(tmp)/'analysis/reading_foundations/editorial_reviews.json',dict(reviews=[dict(evidence_key=fingerprint(row),reject=True,reason='This generated question is not a justified reading need.')]))
            self.assertTrue(apply(tmp,'reading_foundations',[row])[0]['not_for_preparation'])

    def test_broken_pdf_reference_and_learning_widget_are_not_colored_as_explanation(self):
        for quote in ['An enzyme joins the fragments (Figure 17.','The RNA base-pairs with complementary Visualize how splicing happens in a video.']:
            row=dict(status='confirmed',source=dict(quote=quote))
            with tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(apply(tmp,'reading_foundations',[row])[0]['status'],'needs_review')
                self.assertEqual(apply(tmp,'paper_support',[row]),[])
                self.assertEqual(row['status'],'confirmed')

if __name__=='__main__':unittest.main()
