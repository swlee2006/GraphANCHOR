import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from stable_qwen import atomic_json,fingerprint
from background_explanation_precision import apply,graph_grounding,parts,KEY,locator_scope_valid

class PrecisionTests(unittest.TestCase):
 def test_explicit_different_scope_is_withheld_without_topic_specific_rules(self):
  from reading_editorial import apply as editorial
  row=dict(self.row(),scope='different_scope')
  with tempfile.TemporaryDirectory() as tmp:
   out=editorial(tmp,'reading_preparation_review',[row])[0]
   self.assertTrue(out['not_for_preparation']);self.assertIsNone(out['source'])
 def row(self):
  return dict(id='q',target='t',status='partial',source=dict(quote='RNA bases pair.',pdf_page=2),target_span='RNA guides cleavage',question='어떻게 표적을 인식하는가?',explanation='상보적인 결합을 설명합니다.',bridge='상보적 인식의 배경입니다.',limitation='절단 기능은 설명하지 않습니다.')
 def test_narrows_without_replacing_quotes_or_promoting_partial(self):
  r=self.row()
  with tempfile.TemporaryDirectory() as tmp:
   edit=dict(evidence_key=fingerprint(r),keep=True,status='confirmed',target_span='RNA',explanation='상보적인 결합만 설명합니다.',bridge='상보적인 인식만 연결됩니다.',limitation='절단 과정은 미확인입니다.',reason='교과서에 있는 내용만 연결합니다.')
   atomic_json(Path(tmp)/'analysis/background_explanation_precision/report.json',dict(prompt_key=KEY,reviews=[edit]))
   out=apply(tmp,[r])[0]
   self.assertEqual(out['status'],'partial');self.assertEqual(out['source'],r['source']);self.assertEqual(out['target_span'],'RNA')
   self.assertEqual(r['target_span'],'RNA guides cleavage')
   changed=dict(r,source=dict(quote='Different evidence.',pdf_page=2))
   self.assertEqual(apply(tmp,[changed])[0],changed)
 def test_failed_check_is_unreviewed_not_missing_knowledge(self):
  r=self.row()
  with tempfile.TemporaryDirectory() as tmp:
   atomic_json(Path(tmp)/'analysis/background_explanation_precision/report.json',dict(prompt_key=KEY,reviews=[dict(evidence_key=fingerprint(r),keep=False,validation_incomplete=True,reason='형식 검증을 완료하지 못했습니다.')]))
   out=apply(tmp,[r])[0]
   self.assertEqual(out['status'],'needs_review');self.assertFalse(out['not_for_preparation']);self.assertIsNone(out['source'])
 def test_all_locatable_parts_are_exact_paper_text(self):
  target=dict(quote='RNA guides cleavage, whereas DNA binds protein.',frames=[dict(roles=[dict(text='invented'),dict(text='DNA')])])
  spans=parts(target,dict(anchor='RNA',target_span=target['quote'],source=dict(quote='DNA pairs with RNA.')))
  self.assertIn('RNA',spans);self.assertNotIn('invented',spans)
  self.assertTrue(all(s in target['quote'] for s in spans))
 def test_map_locations_require_their_own_grounded_source_and_exclude_alternatives(self):
  job=dict(spans=['spatial or sequential connection','spatial','sequential','amino acids'],
           payload=dict(source_quotes=['The overall shape depends on interactions between amino acids.']))
  quote='interactions between amino acids'
  rows=[dict(part=0,source=0,quote=quote),dict(part=1,source=0,quote=quote),
        dict(part=2,source=0,quote='in the order of the sequence'),
        dict(part=3,source=1,quote=quote),dict(part=3,source=0,quote=quote)]
  self.assertEqual(graph_grounding(job,rows),['spatial','amino acids'])

 def test_general_evidence_cannot_color_experimental_values_or_negated_condition(self):
  job=dict(spans=['pollen tubes','within 72 hours','without an insect pollinator','pollen tubes grew faster under the specific experimental treatment'],
           payload=dict(source_quotes=['Pollen tubes grow through the style of a flower.']))
  rows=[dict(part=i,source=0,quote='Pollen tubes grow through the style') for i in range(4)]
  self.assertEqual(graph_grounding(job,rows),['pollen tubes'])

 def test_generic_or_comparative_locator_does_not_expand_a_related_fact(self):
  self.assertFalse(locator_scope_valid('growth','the intrinsic rate of increase',[]))
  self.assertFalse(locator_scope_valid('different body parts','pollen is placed on a part of the insect’s body',[]))
  self.assertFalse(locator_scope_valid('dispersal and establishment','seeds disperse by wind',[]))
  self.assertTrue(locator_scope_valid('pollen tubes','a pollen tube delivers sperm',[]))
  self.assertTrue(locator_scope_valid('spatial','interactions between amino acids',['spatial or sequential connection']))

if __name__=='__main__':unittest.main()
