import contextlib
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import ModuleType

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import department_connection as connection


class ConnectionTests(unittest.TestCase):
    def test_mac_explicitly_uses_keychain_without_backend_discovery(self):
        backend=ModuleType("keyring.backends.macOS");sentinel=object();backend.Keyring=lambda:sentinel
        with patch.object(connection.sys,"platform","darwin"),patch.dict(sys.modules,{"keyring.backends.macOS":backend}):
            self.assertEqual(connection.storage_name(),"macOS Keychain")
            self.assertIs(connection.vault(),sentinel)

    def test_unsupported_platform_cannot_fall_back_to_plaintext(self):
        with patch.object(connection.sys,"platform","linux"),patch.object(connection.os,"name","posix"):
            with self.assertRaises(RuntimeError):connection.vault()

    def test_noninteractive_configure_cannot_collect_a_key(self):
        with patch.object(connection.sys.stdin,"isatty",return_value=False),patch.object(connection.getpass,"getpass") as prompt:
            with self.assertRaises(RuntimeError):connection.configure()
            prompt.assert_not_called()

    def test_url_rejects_embedded_secrets(self):
        for url in ("https://user:password@school/api","https://school/api?key=secret","file:///tmp/key"):
            with self.assertRaises(ValueError):connection.validate_url(url)

    def test_configure_does_not_serialize_or_print_key(self):
        class Vault:
            def set_password(self,*args):self.saved=args
        class Models:
            def list(self):
                return type("Result",(),dict(data=[type("Model",(),dict(id=connection.DEFAULT_MODEL))()]))()
        class Client:
            models=Models()
            def __enter__(self):return self
            def __exit__(self,*args):pass
        key="TEST_SECRET_NOT_AN_ACTUAL_KEY"
        vault=Vault()
        with TemporaryDirectory() as temp:
            path=Path(temp)/"config.json"
            with patch.object(connection,"CONFIG",path),patch.object(connection.sys.stdin,"isatty",return_value=True),patch.object(connection,"storage_name",return_value="test credential store"),patch("builtins.input",side_effect=["https://school.example/api",""]),patch.object(connection.getpass,"getpass",return_value=key),patch.object(connection,"vault",return_value=vault),patch.object(connection,"make_client",return_value=Client()):
                output=io.StringIO()
                with contextlib.redirect_stdout(output):connection.configure()
            self.assertNotIn(key,path.read_text())
            self.assertNotIn(key,output.getvalue())
            self.assertEqual(key,vault.saved[2])

    def test_child_environment_only_and_no_secret_argument(self):
        key="TEST_SECRET_NOT_AN_ACTUAL_KEY"
        before=os.environ.get("OPENAI_API_KEY")
        config=dict(base_url="https://school.example/api",model="model")
        with patch.object(connection,"connection",return_value=(config,key)),patch.object(connection.subprocess,"run") as run:
            run.return_value.returncode=0
            self.assertEqual(0,connection.run_script(["scripts/run_qwen_recovery1.py","--help"]))
            args,kwargs=run.call_args
            self.assertNotIn(key," ".join(args[0]))
            self.assertEqual(key,kwargs["env"]["OPENAI_API_KEY"])
        self.assertEqual(before,os.environ.get("OPENAI_API_KEY"))

    def test_outside_script_rejected_before_accessing_key(self):
        with patch.object(connection,"connection") as access:
            with self.assertRaises(ValueError):connection.run_script(["../outside.py"])
            access.assert_not_called()


if __name__=="__main__":unittest.main()
