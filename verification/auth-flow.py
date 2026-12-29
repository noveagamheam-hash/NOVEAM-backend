"""Production auth functions exercised with synthetic transactions, no providers."""
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'backend-python/main.py'
TREE = ast.parse(SOURCE.read_text(encoding='utf-8-sig'))


class HTTPException(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail


def fixture(*, fail='', conflict=False, duplicate=False):
    events, queries = [], []
    state = {'active': False, 'committed': False, 'insertions': 0}
    user = dict(id=7, username='member', password_hash='hash')
    class Result:
        def __init__(self, value): self.value = value
        def fetchone(self): return self.value
    class Connection:
        def execute(self, query, params=()):
            queries.append((query, params))
            if 'SELECT 1 FROM users WHERE lower(email)' in query:
                return Result({'exists': 1} if duplicate else None)
            if 'INSERT INTO users(' in query:
                state['insertions'] += 1
                if conflict and state['insertions'] == 1:
                    return Result(None)
                return Result({'id': 7})
            if 'SELECT enabled' in query:
                return Result({'enabled': False})
            return Result(user)
    @contextmanager
    def db():
        state['active'] = True
        try:
            yield Connection()
            state['committed'] = True
            events.append('commit')
        except Exception:
            events.append('rollback')
            raise
        finally:
            state['active'] = False
    def create_session(*args, **kw):
        assert state['active'], 'Session creation must share the registration transaction'
        events.append('session')
        if fail == 'session': raise RuntimeError('Session insert failed')
        return 'enrollment'
    def session_response(row, token):
        assert state['active'], 'Response assembly must happen before commit'
        events.append('response')
        if fail == 'response': raise RuntimeError('Identity read failed')
        return {'token': token, 'user': row}
    namespace = dict(re=re, db=db, HTTPException=HTTPException,
        datetime=datetime, timezone=timezone, hashlib=hashlib,
        RegisterRequest=object, LoginRequest=object, Request=object,
        SELF_SERVICE_ROLES={'Member'}, psycopg=SimpleNamespace(IntegrityError=type('IntegrityError', (Exception,), {})),
        hash_password=lambda password: 'hash', verify_password=lambda password, encoded: password == 'correct-password',
        validate_identity=lambda *args: {}, save_identity=lambda *args: None,
        create_session=create_session, session_response=session_response,
        _check_auth_attempt=lambda *args: None,
        account_security=SimpleNamespace(check_login_risk=lambda *args: None))
    for name in ['normalize_auth_phone', 'register', 'login']:
        node = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == name)
        node.decorator_list = []
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), namespace)
    payload = SimpleNamespace(display_name='Member', full_name='', username='',
        email=' MEMBER@example.test ', phone='+91 (900) 000-0000', role='Member', password='correct-password')
    return namespace, payload, state, events, queries


class AuthChecks(unittest.TestCase):
    def test_phone_formats_normalize_consistently(self):
        ns, *_ = fixture()
        for raw in ['+91 (900) 000-0000', '+919000000000', ' +91.900.000.0000 ']:
            self.assertEqual(ns['normalize_auth_phone'](raw), '+919000000000')
        for raw in ['member1234567', 'abc', '', '123', '9'*16, '++919000000000', '1234+5678']:
            self.assertEqual(ns['normalize_auth_phone'](raw), '')

    def test_registration_session_and_response_precede_commit(self):
        ns, payload, state, events, queries = fixture()
        result = ns['register'](payload)
        self.assertTrue(state['committed'])
        self.assertEqual(events, ['session', 'response', 'commit'])
        self.assertTrue(result['requires_mfa_setup'])
        insert = next(params for query, params in queries if 'INSERT INTO users(' in query)
        self.assertEqual(insert[-2:], ('member@example.test', '+919000000000'))

    def test_failed_session_or_response_rolls_back_registration(self):
        for failure in ['session', 'response']:
            ns, payload, state, events, _ = fixture(fail=failure)
            with self.assertRaises(RuntimeError): ns['register'](payload)
            self.assertFalse(state['committed'])
            self.assertEqual(events[-1], 'rollback')

    def test_username_conflict_retries_in_same_transaction(self):
        ns, payload, state, _, queries = fixture(conflict=True)
        ns['register'](payload)
        inserted = [params[0] for query, params in queries if 'INSERT INTO users(' in query]
        self.assertEqual(inserted, ['member', 'member2'])
        self.assertTrue(state['committed'])

    def test_duplicate_contact_returns_conflict_before_insert(self):
        ns, payload, state, _, _ = fixture(duplicate=True)
        with self.assertRaises(HTTPException) as error: ns['register'](payload)
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(state['insertions'], 0)
        self.assertFalse(state['committed'])

    def test_invalid_registration_contacts_never_write(self):
        for field, value in [('email', '@invalid'), ('email', 'two@@example.test'), ('phone', 'invalid')]:
            ns, payload, state, _, queries = fixture()
            setattr(payload, field, value)
            with self.assertRaises(HTTPException) as error: ns['register'](payload)
            self.assertEqual(error.exception.status_code, 400)
            self.assertEqual(queries, [])

    def test_login_only_enables_phone_matching_for_phone_identifiers(self):
        for identifier, expected in [('+91 (900) 000-0000', '+919000000000'), ('member1234567', ''), ('MEMBER@EXAMPLE.TEST', '')]:
            ns, _, _, _, queries = fixture()
            result = ns['login'](SimpleNamespace(identifier=identifier, username='', password='correct-password', remember=False), object())
            query, params = queries[0]
            self.assertIn("%s<>''", query)
            self.assertIn("regexp_replace(phone, '[^0-9+]', '', 'g')", query)
            self.assertEqual(params[2:4], (expected, expected))
            self.assertTrue(result['requires_mfa_setup'])

    def test_bad_password_does_not_issue_session(self):
        ns, _, _, events, _ = fixture()
        with self.assertRaises(HTTPException) as error:
            ns['login'](SimpleNamespace(identifier='member', username='', password='wrong', remember=False), object())
        self.assertEqual(error.exception.status_code, 401)
        self.assertNotIn('session', events)


if __name__ == '__main__':
    unittest.main()
