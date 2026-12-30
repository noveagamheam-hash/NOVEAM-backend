"""Offline VAPID configuration checks; no network, database or production credentials."""
import base64
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import generate_push_keys
import push_config as config

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
except ImportError:
    ec = None


class PushConfigTests(unittest.TestCase):
    def test_no_implicit_secret_file(self):
        self.assertEqual(config.config({}), ('', '', ''))

    def test_missing_configuration_is_disabled(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(config.configured())
            self.assertEqual(config.configuration_status(), 'not_configured')

    def test_environment_values_are_trimmed(self):
        self.assertEqual(config.config(dict(VAPID_PUBLIC_KEY=' public ', VAPID_PRIVATE_KEY=' private ',
                                           VAPID_SUBJECT=' https://noveam.in ')),
                         ('public', 'private', 'https://noveam.in'))

    def test_explicit_file_works_outside_working_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'push.env'
            path.write_text('# comment\nVAPID_PUBLIC_KEY="public"\nVAPID_PRIVATE_KEY=private\n'
                            'VAPID_SUBJECT=https://noveam.in\n', encoding='utf-8')
            self.assertEqual(config.config({'VAPID_ENV_FILE': str(path)}),
                             ('public', 'private', 'https://noveam.in'))

    def test_partial_environment_never_mixes_key_sources(self):
        values = config.config({'VAPID_PUBLIC_KEY': 'public', 'VAPID_ENV_FILE': '/missing/file'})
        self.assertEqual(values, ('public', '', ''))
        with self.assertRaisesRegex(config.PushConfigurationError, '^incomplete_configuration$'):
            config.validate(values)

    def test_empty_environment_keys_do_not_fall_back(self):
        self.assertEqual(config.config({'VAPID_PUBLIC_KEY': '', 'VAPID_ENV_FILE': '/missing/file'}), ('', '', ''))

    def test_file_error_is_sanitized(self):
        with patch.dict(os.environ, {'VAPID_ENV_FILE': '/private/secret-path'}, clear=True):
            self.assertEqual(config.configuration_status(), 'secret_file_unreadable')

    def test_file_rejects_unknown_duplicate_and_malformed_assignments(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'push.env'
            for text in ('UNRELATED=private-value', 'VAPID_PUBLIC_KEY=x\nVAPID_PUBLIC_KEY=y',
                         'invalid', 'VAPID_SUBJECT="unclosed'):
                path.write_text(text, encoding='utf-8')
                with self.subTest(text=text), self.assertRaisesRegex(config.PushConfigurationError, '^invalid_secret_file$'):
                    config.read_env_file(path)

    def test_invalid_encoding_is_sanitized(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'push.env'
            path.write_bytes(b'\xff')
            with self.assertRaisesRegex(config.PushConfigurationError, '^secret_file_unreadable$'):
                config.read_env_file(path)

    def test_subject_validation(self):
        for subject in ('https://noveam.in', 'mailto:push@example.com'):
            self.assertTrue(config.valid_subject(subject))
        for subject in ('mailto:', 'mailto:REPLACE_WITH_YOUR_CONTACT_EMAIL', 'https://',
                        'http://noveam.in', 'https://user:password@noveam.in', 'https://noveam.in\n',
                        'https://noveam.in:bad', 'mailto:a@example.com?subject=secret'):
            self.assertFalse(config.valid_subject(subject), subject)

    def test_invalid_subject_is_rejected_before_loading_crypto(self):
        with self.assertRaisesRegex(config.PushConfigurationError, '^invalid_subject$'):
            config.validate(('public', 'private', 'mailto:'))

    def test_generator_does_not_overwrite_existing_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'push.env'
            path.write_text('existing-private-configuration', encoding='utf-8')
            self.assertEqual(generate_push_keys.main(['--subject', 'https://noveam.in', '--output', str(path)]), 1)
            self.assertEqual(path.read_text(), 'existing-private-configuration')


@unittest.skipIf(ec is None, 'cryptography dependency unavailable')
class KeyValidationTests(unittest.TestCase):
    def values(self, key=None, raw=False):
        key = key or ec.generate_private_key(ec.SECP256R1())
        public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        private = (key.private_numbers().private_value.to_bytes(32, 'big') if raw else
                   key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        encode = lambda value: base64.urlsafe_b64encode(value).decode().rstrip('=')
        return encode(public), encode(private), 'https://noveam.in'

    def test_der_and_raw_keys(self):
        for raw in (False, True):
            values = self.values(raw=raw)
            self.assertEqual(config.validate(values), values)

    def test_mismatched_keys(self):
        public, _, subject = self.values()
        _, private, _ = self.values()
        with self.assertRaisesRegex(config.PushConfigurationError, '^key_pair_mismatch$'):
            config.validate((public, private, subject))

    def test_malformed_keys(self):
        for values in (('bad-key', 'bad-key', 'https://noveam.in'), self.values(ec.generate_private_key(ec.SECP384R1()))):
            with self.assertRaisesRegex(config.PushConfigurationError, '^invalid_key_material$'):
                config.validate(values)

    def test_generate_and_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'push.env'
            self.assertEqual(generate_push_keys.main(['--subject', 'https://noveam.in', '--output', str(path)]), 0)
            self.assertEqual(generate_push_keys.main(['--check', '--env-file', str(path)]), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
