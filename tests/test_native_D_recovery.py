import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from recover_native_D import conservative_normalize


class ConservativeDRecoveryTests(unittest.TestCase):
    def example(self):
        return dict(events=[dict(predicate=[1,2],participants=[dict(role='actor',span=[0,1],event=None),
            dict(role='target',span=[2,3],event=None)],qualifiers=[dict(kind='comparison',span=[3,5])],
            types=['comparison'],type_scopes=[dict(type='comparison',status='unclear',about=[0],reference=[1],outcome=[])])],
            claims=[dict(events=[0],evidence=[0,5],focus=['Testing','memory'])])

    def test_recovery_only_broadens_qualifier_and_removes_uncertain_roles(self):
        value=self.example();original=copy.deepcopy(value)
        fixed,audit=conservative_normalize(value,['Testing','improves','memory','versus','restudy'])
        self.assertEqual(value,original)
        self.assertEqual(fixed['events'][0]['qualifiers'],[dict(kind='other',span=[3,5])])
        scope=fixed['events'][0]['type_scopes'][0]
        self.assertEqual(scope['status'],'unclear')
        self.assertEqual(scope['about'],[]);self.assertEqual(scope['reference'],[])
        self.assertEqual(fixed['events'][0]['predicate'],original['events'][0]['predicate'])
        self.assertEqual(fixed['events'][0]['participants'],original['events'][0]['participants'])
        self.assertEqual(fixed['claims'],original['claims']);self.assertEqual(len(audit),2)

    def test_invalid_source_spans_and_unknown_qualifier_types_remain_rejected(self):
        value=self.example();value['events'][0]['predicate']=[99,100]
        with self.assertRaises(ValueError):conservative_normalize(value,['Testing','improves','memory','versus','restudy'])
        value=self.example();value['events'][0]['qualifiers'][0]['kind']='invented_relation'
        with self.assertRaises(ValueError):conservative_normalize(value,['Testing','improves','memory','versus','restudy'])


if __name__=='__main__':unittest.main()
