"""Participant-only call status uses the real route body with controlled rows."""
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from test_page_account import route_function, HttpError


class DockCallStatusTests(unittest.TestCase):
    def test_answer_locks_call_and_rejects_a_second_answer(self):
        from datetime import datetime, timezone
        call = {'id': 5, 'caller_user_id': 1, 'callee_user_id': 2,
                'status': 'ringing', 'meeting_id': 7}
        queries = []
        class Result:
            def fetchone(self):
                return call
        class Connection:
            def execute(self, sql, args=()):
                queries.append(sql)
                if "SET status='active'" in sql:
                    call['status'] = 'active'
                return Result()
        @contextmanager
        def db():
            yield Connection()
        scope = dict(db=db, current_user=lambda auth: ({'id': 2}, None),
                     HTTPException=HttpError, datetime=datetime, timezone=timezone,
                     _require_unblocked=lambda *args: None)
        action = route_function('direct_call_action', scope)
        self.assertEqual(action(5, SimpleNamespace(action='accept'), 'synthetic')['status'], 'active')
        self.assertIn('FOR UPDATE', queries[0])
        with self.assertRaises(HttpError) as error:
            action(5, SimpleNamespace(action='accept'), 'synthetic')
        self.assertEqual(error.exception.status_code, 409)

    def test_only_participants_receive_status_and_private_cache_is_disabled(self):
        call = {'id': 5, 'caller_user_id': 1, 'callee_user_id': 2,
                'status': 'active', 'meeting_id': 7, 'call_type': 'video'}
        for uid in (1, 2, 3):
            with self.subTest(uid=uid):
                calls = []
                class Result:
                    def fetchone(self):
                        return call if uid in (1, 2) else None
                class Connection:
                    def execute(self, sql, args):
                        calls.append((sql, args))
                        return Result()
                @contextmanager
                def db():
                    yield Connection()
                scope = dict(db=db, current_user=lambda auth: ({'id': uid}, None),
                             HTTPException=HttpError)
                route = route_function('direct_call_status', scope)
                response = SimpleNamespace(headers={})
                if uid in (1, 2):
                    self.assertEqual(route(5, response, 'synthetic'), call)
                else:
                    with self.assertRaises(HttpError) as error:
                        route(5, response, 'synthetic')
                    self.assertEqual(error.exception.status_code, 404)
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
                self.assertEqual(calls[0][1], (5, uid, uid))
                self.assertIn('caller_user_id=%s OR callee_user_id=%s', calls[0][0])


if __name__ == '__main__':
    unittest.main()
