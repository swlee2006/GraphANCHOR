import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import audit_publication as audit


class PublicationSafetyTests(unittest.TestCase):
    def test_private_material_and_credentials_are_rejected_by_path(self):
        for path in ['outputs/run/result.json','data/paper.pdf','docs/irb_consent.md','.env','docs/draft.docx','private_archive/note.md']:
            self.assertTrue(audit.forbidden_public_path(path),path)
        for path in ['README.md','examples/evaluation-summary.json','scripts/paper_readiness.py','web/demo/logo.png','web/demo/vendor/cytoscape.LICENSE']:
            self.assertFalse(audit.forbidden_public_path(path),path)

    def test_secret_values_are_never_returned(self):
        secret='sk-'+'x'*30
        result=audit.findings(secret.encode(),'example.py')
        self.assertEqual(result[0]['kind'],'api_key')
        self.assertNotIn(secret,json.dumps(result))

    def test_main_fails_when_a_secret_is_found_without_printing_it(self):
        secret='sk-'+'x'*30
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp)/'example.py').write_text(secret)
            output=io.StringIO()
            with patch.object(audit,'ROOT',Path(temp)),patch.object(audit,'git',return_value=b'example.py\0'),patch.object(sys,'argv',['audit_publication.py']),contextlib.redirect_stdout(output):
                with self.assertRaises(SystemExit) as error:audit.main()
            self.assertEqual(error.exception.code,1)
            self.assertNotIn(secret,output.getvalue())


if __name__=='__main__':unittest.main()
