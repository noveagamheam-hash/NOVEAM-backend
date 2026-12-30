"""Offline configuration unit tests. No SDK, database, or external calls.

Run: python verification/render-config.py
These tests do not verify FastAPI routing or live Firebase credentials.
"""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'backend-python'
spec = importlib.util.spec_from_file_location('render_firebase_config', ROOT / 'firebase_config.py')
config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(config)

# This is intentionally not a real key; certificate validation is a separate SDK test.
KEY = '-----BEGIN PRIVATE KEY-----\nsynthetic\n-----END PRIVATE KEY-----\n'
ACCOUNT = dict(type='service_account', project_id='synthetic-project',
               client_email='synthetic@example.invalid', private_key=KEY)


class FirebaseConfigurationTests(unittest.TestCase):
    def load(self, env):
        with patch.dict(os.environ, env, clear=True):
            return config.service_account_info()

    def test_absent_credentials_do_not_use_implicit_adc(self):
        self.assertIsNone(self.load({}))

    def test_split_variables_normalize_literal_newlines(self):
        result = self.load(dict(FIREBASE_PROJECT_ID=ACCOUNT['project_id'],
                                FIREBASE_CLIENT_EMAIL=ACCOUNT['client_email'],
                                FIREBASE_PRIVATE_KEY=KEY.replace('\n', '\\n')))
        self.assertEqual(result['private_key'], KEY)

    def test_json_normalizes_crlf_and_preserves_other_fields(self):
        result = self.load({'FIREBASE_SERVICE_ACCOUNT_JSON': json.dumps(
            {**ACCOUNT, 'private_key': KEY.replace('\n', '\r\n'), 'private_key_id': 'synthetic'})})
        self.assertEqual(result['private_key'], KEY)
        self.assertEqual(result['private_key_id'], 'synthetic')

    def test_explicit_secret_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'service-account.json'
            path.write_text(json.dumps(ACCOUNT), encoding='utf-8')
            self.assertEqual(self.load({'GOOGLE_APPLICATION_CREDENTIALS': str(path)})['private_key'], KEY)

    def test_json_takes_precedence_over_split_credentials(self):
        result = self.load({'FIREBASE_SERVICE_ACCOUNT_JSON': json.dumps(ACCOUNT),
                            'FIREBASE_PRIVATE_KEY': 'invalid'})
        self.assertEqual(result['private_key'], KEY)

    def test_failures_are_sanitized_and_do_not_fall_back(self):
        cases = [
            ({'FIREBASE_SERVICE_ACCOUNT_JSON': 'secret-invalid-json'}, 'invalid_service_account_json'),
            ({'FIREBASE_SERVICE_ACCOUNT_JSON': '[]'}, 'invalid_service_account_json'),
            ({'FIREBASE_SERVICE_ACCOUNT_JSON': json.dumps({**ACCOUNT, 'type': 'authorized_user'})}, 'invalid_credential_type'),
            ({'FIREBASE_PROJECT_ID': 'synthetic'}, 'missing_client_email'),
            ({'FIREBASE_SERVICE_ACCOUNT_JSON': json.dumps({**ACCOUNT, 'private_key': 'secret-bad-pem'})}, 'invalid_private_key_format'),
            ({'GOOGLE_APPLICATION_CREDENTIALS': '/missing/synthetic-service-account.json'}, 'credential_file_unreadable'),
        ]
        for env, label in cases:
            with self.subTest(label=label), self.assertRaises(config.FirebaseConfigurationError) as error:
                self.load(env)
            self.assertEqual(str(error.exception), label)


if __name__ == '__main__':
    unittest.main(verbosity=2)
