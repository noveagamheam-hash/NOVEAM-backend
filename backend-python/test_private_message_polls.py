"""Direct-message poll routes execute with small controlled database rows."""
from contextlib import contextmanager
from datetime import datetime, timezone
import asyncio
import ast
import copy
import json
import unittest
from types import SimpleNamespace
from pathlib import Path

from test_page_account import route_function, HttpError


def async_route(name, scope):
    tree = ast.parse((Path(__file__).parent / "main.py").read_text(encoding="utf-8"))
    node = copy.deepcopy(next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name))
    node.decorator_list = []
    node.args.defaults = []
    node.returns = None
    for arg in node.args.args:
        arg.annotation = None
    exec(compile(ast.Module(body=[node], type_ignores=[]), "private_message_poll_route", "exec"), scope)
    return scope[name]


class PrivateMessagePollTests(unittest.TestCase):
    def scope(self, db, uid=1):
        class Hub:
            async def send(self, *args):
                self.event = args
        hub = Hub()
        return dict(
            db=db, current_user=lambda _auth: ({"id": uid}, None),
            HTTPException=HttpError, datetime=datetime, timezone=timezone,
            json=json, realtime_hub=hub, create_notification=lambda *args: None,
            _require_unblocked=lambda *args: None, are_connected=lambda *args: True,
            PrivateMessagePollCreate=SimpleNamespace, PrivateMessagePollVote=SimpleNamespace,
        ), hub

    def test_create_poll_adds_a_real_private_message_and_notifies_peer(self):
        seen = []
        class Result:
            def fetchone(self):
                return {"id": 101 if "private_messages" in seen[-1] else 8}
        class Connection:
            def execute(self, sql, args=()):
                seen.append(sql)
                return Result()
        @contextmanager
        def db():
            yield Connection()
        scope, hub = self.scope(db)
        notices = []
        scope["create_notification"] = lambda *args: notices.append(args)
        route = async_route("create_private_message_poll", scope)
        result = asyncio.run(route(2, SimpleNamespace(question="Favorite?", options=["Blue", "Green"]), "token"))
        self.assertEqual(result["message_id"], 101)
        self.assertIn("INSERT INTO private_messages", seen[1])
        self.assertIn("INSERT INTO private_message_polls", seen[2])
        self.assertEqual(hub.event[0], 2)
        self.assertEqual(hub.event[1]["message_id"], 101)
        self.assertEqual(notices[0][1:3], (2, 1))

    def test_get_messages_replaces_poll_stub_with_poll_card_data(self):
        message = {"id": 101, "sender_user_id": 1, "receiver_user_id": 2,
                   "body": "Favorite?", "created_at": "2026-01-01T00:00:00Z", "read_at": None}
        poll = {"id": 8, "message_id": 101, "sender_user_id": 1, "receiver_user_id": 2,
                "question": "Favorite?", "options_json": '["Blue", "Green"]',
                "created_at": "2026-01-01T00:00:00Z"}
        class Result:
            def __init__(self, rows=None, row=None): self.rows, self.row = rows, row
            def fetchall(self): return self.rows or []
            def fetchone(self): return self.row
        class Connection:
            def execute(self, sql, args=()):
                if "FROM private_messages" in sql: return Result(rows=[message])
                if "FROM private_message_polls" in sql: return Result(rows=[poll])
                if "COUNT(*) n" in sql: return Result(rows=[{"option_index": 1, "n": 2}])
                if "SELECT option_index FROM private_message_poll_votes" in sql: return Result(row={"option_index": 1})
                return Result(row=None)
        @contextmanager
        def db(): yield Connection()
        scope, _ = self.scope(db)
        scope["_communication_settings_row"] = lambda *_args: {"read_receipts": False}
        scope["message_user"] = lambda *_args: {"id": 2}
        route = route_function("get_private_messages", scope)
        result = route(2, 100, "token")
        self.assertEqual(len(result["messages"]), 1)
        self.assertEqual(result["messages"][0]["kind"], "poll")
        self.assertEqual(result["messages"][0]["votes"], {"1": 2})
        self.assertEqual(result["messages"][0]["my_vote"], 1)

    def test_vote_rejects_nonparticipants_and_invalid_options(self):
        poll = {"id": 8, "sender_user_id": 1, "receiver_user_id": 2,
                "options_json": '["Blue", "Green"]'}
        class Result:
            def fetchone(self): return poll
        class Connection:
            def execute(self, sql, args=()): return Result()
        @contextmanager
        def db(): yield Connection()
        scope, _ = self.scope(db, uid=3)
        route = route_function("vote_private_message_poll", scope)
        with self.assertRaises(HttpError) as missing:
            route(8, SimpleNamespace(option_index=0), "token")
        self.assertEqual(missing.exception.status_code, 404)
        scope, _ = self.scope(db, uid=2)
        route = route_function("vote_private_message_poll", scope)
        with self.assertRaises(HttpError) as invalid:
            route(8, SimpleNamespace(option_index=2), "token")
        self.assertEqual(invalid.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
