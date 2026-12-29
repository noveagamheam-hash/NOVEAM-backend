"""Execute the production message handler with a transactional fake database."""
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'backend-python/main.py'


class DeliveryChecks(unittest.TestCase):
    def exercise(self, fail_commit=False, body='hello'):
        events, tasks = [], []
        class Result:
            def fetchone(self):
                return {'id': 42, 'body': body}
        class Connection:
            def execute(self, *args):
                events.append('sql')
                return Result()
        @contextmanager
        def db():
            yield Connection()
            if fail_commit:
                raise RuntimeError('commit failed')
            events.append('commit')
        class BackgroundTasks:
            def add_task(self, *args):
                events.append('queued')
                tasks.append(args)
        class HTTPException(Exception):
            def __init__(self, status, detail):
                self.status_code = status
        namespace = dict(db=db, BackgroundTasks=BackgroundTasks,
            PrivateMessageCreate=object, Optional=__import__('typing').Optional,
            Header=lambda **kw: None, datetime=datetime, timezone=timezone,
            current_user=lambda _: ({'id': 7}, None),
            _require_unblocked=lambda *args: None, are_connected=lambda *args: True,
            create_notification=lambda *args: None, audit=lambda *args: None,
            HTTPException=HTTPException, realtime_hub=SimpleNamespace(send='hub.send'))
        node = next(n for n in ast.parse(SOURCE.read_text(encoding='utf-8-sig')).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'send_private_message')
        node.decorator_list = []
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), namespace)
        try:
            result = namespace['send_private_message'](9, SimpleNamespace(body=body), BackgroundTasks())
        except Exception as exc:
            return events, tasks, exc
        return events, tasks, result

    def test_event_is_queued_after_commit_with_persisted_id(self):
        events, tasks, result = self.exercise()
        self.assertEqual(events[-2:], ['commit', 'queued'])
        self.assertEqual(result['id'], 42)
        self.assertEqual(tasks, [('hub.send', 9, {'type': 'message', 'user_id': 7, 'message_id': 42})])

    def test_commit_failure_never_queues_delivery(self):
        _, tasks, error = self.exercise(fail_commit=True)
        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(tasks, [])

    def test_empty_message_never_writes_or_notifies(self):
        events, tasks, error = self.exercise(body='   ')
        self.assertEqual(error.status_code, 400)
        self.assertEqual((events, tasks), ([], []))


if __name__ == '__main__':
    unittest.main()
