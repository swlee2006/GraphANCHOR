import sys
from pathlib import Path
import unittest
import json
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from qwen_failure_guard import FailureCircuit,safe_error

class GuardTests(unittest.TestCase):
    def test_configured_model_repair_preserves_attempt_and_validates_again(self):
        from run_kg_native_pilot import run
        model='Qwen-test-configured'
        def response(raw):return SimpleNamespace(model=model,choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=raw))],usage=None)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=root/'inputs.json'
            inputs.write_text(json.dumps([dict(id='r',source='paper',text='Memory persists.',tokens=['Memory','persists','.'])]))
            with patch.dict('os.environ',dict(OPENAI_MODEL=model,GRAPHANCHOR_LLM_MODEL=model,OPENAI_BASE_URL='http://localhost:1/v1',OPENAI_API_KEY='test-only')),patch('run_kg_native_pilot.OpenAI') as client:
                client.return_value.__enter__.return_value.chat.completions.create.side_effect=[response('{}'),response('{"events":[]}')]
                run('none',1,inputs,root/'result')
            folder=root/'result/none'
            result=json.loads((folder/'r.response.json').read_text())
            self.assertEqual(result['status'],'valid')
            self.assertIn('validation_repair',result)
            prior=list((folder/'prior_attempts').glob('*.response.json'))
            self.assertEqual(len(prior),1)
            self.assertEqual(json.loads(prior[0].read_text())['status'],'invalid_output')

    def test_three_failures_trip(self):
        c=FailureCircuit()
        self.assertFalse(c.record(False));self.assertFalse(c.record(False))
        self.assertTrue(c.record(False));self.assertEqual(c.failed,3)
    def test_success_resets_streak(self):
        c=FailureCircuit()
        for valid in [False,False,True,False,False]:c.record(valid)
        self.assertFalse(c.tripped);self.assertEqual(c.valid,1)
    def test_trip_is_sticky(self):
        c=FailureCircuit(1);c.record(False)
        self.assertTrue(c.record(True))
    def test_remote_error_redacts_credentials(self):
        e=Exception();e.body={"error":{"message":"bad secret123 Bearer abc sk-secret", "param":"max_tokens"}}
        result=safe_error(e,["secret123"])
        self.assertNotIn("secret123",result["message"]);self.assertNotIn("Bearer abc",result["message"])
        self.assertNotIn("sk-secret",result["message"]);self.assertEqual(result["param"],"max_tokens")
    def test_runner_does_not_send_entire_queue_after_failures(self):
        from run_kg_native_pilot import run
        from stable_qwen import MODEL
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);inputs=root/"inputs.json"
            inputs.write_text(json.dumps([dict(id=f"r{i}",source="paper",text="A.",tokens=["A","."]) for i in range(12)]),encoding="utf-8")
            with patch.dict("os.environ",dict(OPENAI_MODEL=MODEL,OPENAI_BASE_URL="http://127.0.0.1:1/v1",OPENAI_API_KEY="test-only")),patch("run_kg_native_pilot.OpenAI",side_effect=ConnectionError("test failure")):
                with self.assertRaises(RuntimeError):run("low",12,inputs,root/"result",root/"progress.json")
            stop=json.loads((root/"result/low/circuit_stop.json").read_text())
            self.assertEqual(stop["valid"],0)
            self.assertLessEqual(stop["failed"],4)
            self.assertGreaterEqual(stop["not_requested"],8)
if __name__=="__main__":unittest.main()
