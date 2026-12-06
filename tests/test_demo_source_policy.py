import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import run_readiness_demo_cases as cases


class DemoSourcePolicyTests(unittest.TestCase):
    def test_cas9_requires_a_local_source_without_private_git_history(self):
        config=json.loads(cases.CONFIG.read_text(encoding='utf-8'))
        case=next(row for row in config['cases'] if row['id']=='biology_cas9')
        self.assertTrue(case['requires_local_paper'])
        self.assertNotIn('paper_git_blob',case)
        with tempfile.TemporaryDirectory() as temp,patch.object(cases,'SOURCE_ROOT',Path(temp)),patch.object(cases,'download') as download:
            with self.assertRaisesRegex(ValueError,'lawfully obtained paper PDF'):cases.prepare(case)
            download.assert_not_called()


if __name__=='__main__':unittest.main()
