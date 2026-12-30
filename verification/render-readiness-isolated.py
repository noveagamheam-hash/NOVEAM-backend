"""Execute readiness functions in isolation; this is not an HTTP/DB integration test."""
import ast
import logging
import os
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

SOURCE = Path(__file__).resolve().parents[1] / 'backend-python/main.py'
TREE = ast.parse(SOURCE.read_text(encoding='utf-8-sig'))


class HTTPException(Exception):
    pass


class Response:
    def __init__(self, content, status_code=200, headers=None):
        self.content, self.status_code, self.headers = content, status_code, headers


def fixture():
    events, queries = [], []
    clock = SimpleNamespace(value=100.0)
    def connect(*args, **kwargs):
        events.append(kwargs)
        return Connection()
    class Connection:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def execute(self, query):
            queries.append(query)
    namespace = dict(
        JSONResponse=Response, HTTPException=HTTPException, logging=logging,
        safe_log=lambda *args: None, os=os, urlsplit=urlsplit,
        startup_complete=False, firebase_initialized=False,
        account_security=SimpleNamespace(cipher=lambda: object()),
        psycopg=SimpleNamespace(connect=connect), DATABASE_URL='synthetic',
        time=SimpleNamespace(monotonic=lambda: clock.value),
        _readiness_lock=threading.Lock(), _readiness_checked_at=0.0,
        _readiness_database_ok=False, LIVEKIT_URL='', LIVEKIT_API_KEY='', LIVEKIT_API_SECRET='',
    )
    names = {'_env_bool', 'application_liveness', 'application_readiness', 'database_ready', 'check_livekit_settings'}
    functions = [node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert len(functions) == len(names)
    for node in functions:
        node.decorator_list = []
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(SOURCE), 'exec'), namespace)
    return namespace, events, queries, clock


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.ns, self.events, self.queries, self.clock = fixture()

    def test_liveness_does_not_open_database(self):
        response = self.ns['application_liveness']()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, {'status': 'ok'})
        self.assertEqual(self.events, [])

    def test_readiness_requires_finished_startup(self):
        response = self.ns['application_readiness']()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.events, [])

    def test_database_probe_cache_and_expiry(self):
        self.ns['startup_complete'] = True
        for _ in range(2):
            self.assertEqual(self.ns['application_readiness']().status_code, 200)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0]['connect_timeout'], 2)
        self.assertIn("SET LOCAL statement_timeout = '1500ms'", self.queries)
        self.clock.value += 6
        self.assertTrue(self.ns['database_ready']())
        self.assertEqual(len(self.events), 2)

    def test_database_failure_returns_generic_unavailability(self):
        self.ns['startup_complete'] = True
        def fail(*args, **kwargs):
            raise ValueError('synthetic-secret')
        self.ns['psycopg'].connect = fail
        response = self.ns['application_readiness']()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.content, {'status': 'unavailable'})

    def test_required_firebase_is_checked_locally(self):
        self.ns['startup_complete'] = True
        os.environ['NOVEAM_FIREBASE_REQUIRED'] = '1'
        self.assertEqual(self.ns['application_readiness']().status_code, 503)
        self.assertEqual(self.events, [])
        self.ns['firebase_initialized'] = True
        self.assertEqual(self.ns['application_readiness']().status_code, 200)

    def test_invalid_mfa_prevents_readiness(self):
        self.ns['startup_complete'] = True
        def fail():
            raise HTTPException('synthetic-invalid-key')
        self.ns['account_security'].cipher = fail
        self.assertEqual(self.ns['application_readiness']().status_code, 503)
        self.assertEqual(self.events, [])

    def test_livekit_requires_complete_valid_websocket_configuration(self):
        self.assertFalse(self.ns['check_livekit_settings']())
        self.ns.update(LIVEKIT_API_KEY='synthetic', LIVEKIT_API_SECRET='synthetic')
        for url in ('https://example.invalid', 'wss://', 'wss://example.invalid:bad', 'wss://user:pass@example.invalid'):
            self.ns['LIVEKIT_URL'] = url
            self.assertFalse(self.ns['check_livekit_settings']())
        self.ns['LIVEKIT_URL'] = 'wss://example.invalid'
        self.assertTrue(self.ns['check_livekit_settings']())


if __name__ == '__main__':
    unittest.main(verbosity=2)
