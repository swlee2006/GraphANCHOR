import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from paper_content_roles import validate, recover_batch
from concept_event_projection import contrast_prefix, predicate_label
from reading_foundations import exercise
from background_requirements import units_from_D


class Recovery(unittest.TestCase):
    def test_empty_secondary_list(self):
        row=dict(id="x",quote="Example")
        answer=dict(id="x",primary="method",roles=[],importance=1)
        self.assertEqual(validate(dict(sentences=[answer]),[row])["x"]["roles"],["method"])
        with self.assertRaises(ValueError):
            validate(dict(sentences=[dict(answer,primary='unknown')]),[row])

    def test_partial_retry(self):
        rows=[dict(id=k,quote=k) for k in 'ab']
        a=dict(id='a',primary='result',roles=[],importance=3)
        b=dict(a,id='b')
        self.assertEqual(len(recover_batch(dict(sentences=[a]),dict(sentences=[b]),rows)),2)
        with self.assertRaises(ValueError):
            recover_batch(dict(sentences=[a,a]),dict(sentences=[b]),rows)

    def test_contrast(self):
        p=dict(quote='X had no effect',source='paper',parent_proposition_id='p',parent_start_char=0,
               display_eligible=True,pdf_page=1,proposition_id='a',event_id='e',
               predicate=dict(text='had no effect',start=2),arguments=[dict(start=6,text='no',role='ARGM-NEG')])
        q=dict(p,quote=p['quote']+', but Y increased',proposition_id='b',event_id='f')
        self.assertTrue(contrast_prefix(p,q))
        self.assertFalse(contrast_prefix(p,dict(q,parent_start_char=20)))
        self.assertEqual(predicate_label(p),'had no effect')
        self.assertEqual(units_from_D(dict(events=[p,q]))['b']['event_ids'],['f','e'])

    def test_exercises(self):
        self.assertTrue(exercise('2. Describe how water affects growth.'))
        self.assertFalse(exercise('Growth is limited by water.'))
