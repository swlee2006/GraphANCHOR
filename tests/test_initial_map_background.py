"""The initial map requests only missing E and never repeats textbook D."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from shared_textbook_background import prepare_initial_map,review_selected
from stable_qwen import atomic_json


class InitialMapTests(unittest.TestCase):
    def test_actual_map_selection_and_incomplete_status(self):
        before=dict(goals=[])
        after=dict(goals=[dict(target=dict(id='selected'),coverage=dict(status='not_reviewed'))])
        with tempfile.TemporaryDirectory() as tmp, patch('run_focused_claim_relations.load',return_value=({},[],{})),patch('reading_scope.default_limit',return_value=1),patch('concept_event_projection.project_concepts',return_value=dict(claims=[dict(proposition_id='selected')])),patch('shared_textbook_background.read_report',side_effect=[before,after]),patch('shared_textbook_background.review_selected',return_value=dict(new_E_targets=1,new_textbook_D_requests=0)) as review:
            result=prepare_initial_map(tmp)
            review.assert_called_once_with(tmp,['selected'])
            self.assertEqual(result['status'],'partial')
            self.assertEqual(result['pending'],['selected'])

    def test_finished_selected_targets_make_no_model_calls(self):
        report=dict(source_key='source',goals=[dict(target=dict(id='done'),coverage=dict(status='unanswered'))])
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'analysis/document_background';folder.mkdir(parents=True)
            atomic_json(folder/'tasks.json',[dict(goal=dict(target=dict(id='done'))),dict(goal=dict(target=dict(id='other')))])
            with patch('run_focused_claim_relations.load',return_value=({},[],{})),patch('shared_textbook_background.read_report',return_value=report),patch('shared_textbook_background.assess_batch') as infer:
                result=review_selected(tmp,['done'])
                infer.assert_not_called()
                self.assertEqual(result['new_E_targets'],0)
                self.assertEqual(result['new_E_requests'],0)

    def test_no_shared_evidence_is_unavailable_not_absent(self):
        with tempfile.TemporaryDirectory() as tmp,patch('run_focused_claim_relations.load',return_value=({},[],{})),patch('reading_scope.default_limit',return_value=1),patch('concept_event_projection.project_concepts',return_value=dict(claims=[dict(proposition_id='selected')])),patch('shared_textbook_background.read_report',return_value=None),patch('shared_textbook_background.review_selected') as infer:
            result=prepare_initial_map(tmp);infer.assert_not_called()
            self.assertEqual(result['status'],'unavailable')
            self.assertEqual(result['new_E_targets'],0)


if __name__=='__main__':unittest.main()
