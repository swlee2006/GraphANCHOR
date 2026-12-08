"""Saved preparation quotes use the existing in-app exact PDF highlighter."""
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import fitz
from fastapi.testclient import TestClient
from demo_api import create_app


class PreparedSourceLocationTests(unittest.TestCase):
    def test_only_current_saved_sources_can_be_highlighted_at_their_own_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run=root/str(uuid.uuid4());(run/'inputs').mkdir(parents=True)
            quote='Complementary bases form hydrogen bonds between the two DNA strands.'
            for name in ['paper','textbook']:
                with fitz.open() as doc:
                    doc.new_page().insert_text((40,80),quote);doc.new_page().insert_text((40,80),'Another page contains different source material.');doc.save(run/'inputs'/f'{name}.pdf')
            saved=dict(figures=[dict(source=dict(id='paper-caption-1',source='paper',pdf_page=1,quote=quote))],knowledge=[dict(id='paper-unit',source='paper',pdf_page=1,quote=quote,coverage=dict(answers=[]),supporting_sentences=[dict(source=dict(id='paper-support-1',source='paper',pdf_page=1,quote=quote))],preparation=[dict(status='partial',sources=[dict(id='passage-1',source='base',pdf_page=1,quote=quote)],source=None),dict(status='needs_review',source=dict(id='pending',source='base',pdf_page=1,quote=quote))])])
            with patch('paper_readiness.snapshot',return_value=saved),TestClient(create_app(root)) as client:
                url=f'/api/runs/{run.name}/source-page'
                response=client.get(url,params=dict(source='base',page=1,knowledge_id='passage-1',quote='Client supplied unrelated text.'))
                self.assertEqual(response.status_code,200);self.assertEqual(response.json()['quote'],quote)
                self.assertEqual(response.json()['match_status'],'matched');self.assertTrue(response.json()['highlights'])
                self.assertEqual(client.get(url,params=dict(source='base',page=2,knowledge_id='passage-1')).status_code,422)
                self.assertEqual(client.get(url,params=dict(source='paper',page=1,knowledge_id='passage-1')).status_code,422)
                self.assertEqual(client.get(url,params=dict(source='base',page=1,knowledge_id='missing')).status_code,404)
                self.assertEqual(client.get(url,params=dict(source='base',page=1,knowledge_id='pending')).status_code,404)
                self.assertEqual(client.get(url,params=dict(source='base',page=1,knowledge_id='passage-1',event_id='another')).status_code,422)
                response=client.get(url,params=dict(source='paper',page=1,knowledge_id='paper-support-1'))
                self.assertEqual(response.status_code,200);self.assertEqual(response.json()['match_status'],'matched')
                self.assertEqual(client.get(url,params=dict(source='base',page=1,knowledge_id='paper-support-1')).status_code,422)
                self.assertEqual(client.get(url,params=dict(source='paper',page=2,knowledge_id='paper-support-1')).status_code,422)
                self.assertEqual(client.get(url,params=dict(source='paper',page=1,knowledge_id='paper-caption-1')).json()['match_status'],'matched')
            with patch('paper_readiness.snapshot',side_effect=ValueError('Changed textbook source')),TestClient(create_app(root)) as client:
                self.assertEqual(client.get(url,params=dict(source='base',page=1,knowledge_id='passage-1')).status_code,422)


if __name__=='__main__':unittest.main()
