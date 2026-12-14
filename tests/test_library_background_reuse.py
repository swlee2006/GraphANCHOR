import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import fitz
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from learning_library import LearningLibrary,source_book
from library_background_reuse import merge
from background_explanation_precision import KEY
from stable_qwen import atomic_json

def pdf(path,text):
 with fitz.open() as doc:
  page=doc.new_page();page.insert_text((50,80),text);doc.save(path)
 return path

class ReuseTests(unittest.TestCase):
 def test_verified_book_evidence_survives_addition_and_reordering(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);lib=LearningLibrary(root)
   a=lib.register(pdf(root/'a.pdf','RNA complementary base pairing'),'a.pdf','Biology')
   b=lib.register(pdf(root/'b.pdf','Forces and acceleration in mechanics'),'b.pdf','Physics')
   old=root/'single';new=root/'combined';lib.compose(old,[a['id']]);lib.compose(new,[b['id'],a['id']])
   paper=pdf(root/'p.pdf','RNA guides a new DNA cleavage mechanism.')
   for run in [old,new]:(run/'inputs/paper.pdf').write_bytes(paper.read_bytes())
   atomic_json(old/'analysis/background_explanation_precision/report.json',dict(prompt_key=KEY))
   row=dict(id='q',target='t',question='상보적인 인식은 어떻게 되는가?',status='partial',intent='how',knowledge_type='mechanism',target_span='RNA',source=dict(source='base',quote='RNA complementary base pairing',pdf_page=1),precision_review=dict(reason='검증된 근거입니다.'))
   saved=dict(model='unit-model',targets=[dict(id='t',quote='RNA guides cleavage.')],requirements=[row],counts={})
   empty=dict(saved,requirements=[])
   with patch('prepared_background.read_prepared',return_value=saved),patch('execution_protocol.current_model',return_value='unit-model'):
    result=merge(new,empty);self.assertEqual(len(result['requirements']),1)
    reused=result['requirements'][0];self.assertEqual(reused['source']['pdf_page'],2)
    self.assertEqual(source_book(new,2)['title'],'Biology');self.assertEqual(reused['status'],'partial')
    self.assertEqual(row['source']['pdf_page'],1)
    self.assertEqual(len(merge(new,result)['requirements']),1)
   # A different target or different paper cannot inherit this explanation.
   with patch('prepared_background.read_prepared',return_value=dict(saved,targets=[dict(id='t',quote='Other scientific assertion.')])),patch('execution_protocol.current_model',return_value='unit-model'):
    self.assertFalse(merge(new,empty)['requirements'])
   (new/'inputs/paper.pdf').write_bytes((root/'b.pdf').read_bytes())
   with patch('prepared_background.read_prepared',return_value=saved),patch('execution_protocol.current_model',return_value='unit-model'):self.assertFalse(merge(new,empty)['requirements'])
if __name__=='__main__':unittest.main()
