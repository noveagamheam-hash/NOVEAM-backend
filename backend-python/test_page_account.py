"""Dependency-free checks of the actual Page feed route bodies and permissions."""
import ast
from pathlib import Path
from contextlib import contextmanager
import unittest
from page_directory import directory_query

SOURCE = ast.parse((Path(__file__).parent / 'main.py').read_text(encoding='utf-8'))


def route_function(name, scope):
    import copy
    node = copy.deepcopy(next(n for n in SOURCE.body if isinstance(n, ast.FunctionDef) and n.name == name))
    node.decorator_list = []
    node.args.defaults = []
    node.returns = None
    for arg in node.args.args:
        arg.annotation = None
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'page_account_route', 'exec'), scope)
    return scope[name]


class HttpError(Exception):
    def __init__(self, code, detail):
        self.status_code = code
        super().__init__(detail)


class PageAccountTests(unittest.TestCase):
    def scope(self, rows, exists=True, role='Editor'):
        self.calls = []
        class Result:
            def fetchall(self):
                return rows
            def fetchone(self):
                return {'id': 4} if exists else None
        class Connection:
            def execute(inner, sql, args=()):
                self.calls.append((sql, args))
                return Result()
        @contextmanager
        def db():
            yield Connection()
        return dict(db=db, current_user=lambda auth: ({'id': 7}, None),
                    serialize_page_post=lambda row, viewer: {**row, 'viewer': viewer},
                    _page_post_permission=lambda conn, page_id, user_id: ({'id': page_id}, role, role in ('Owner','Admin','Editor')),
                    HTTPException=HttpError)

    def test_managed_directory_includes_owners_admins_editors(self):
        sql, args = directory_query(7, managed=True, limit=100)
        self.assertIn('owner_user_id=%s OR EXISTS', sql)
        self.assertIn("m.role IN ('Admin','Editor')", sql)
        self.assertIn('m.page_id=organization_pages.id', sql)
        self.assertEqual(args, [7, 7, 101, 0])

    def test_all_pages_feed_lookahead_and_parameters(self):
        scope = self.scope([{'id': n} for n in range(13)])
        result = route_function('page_feed', scope)(authorization='synthetic', limit=12, offset=24)
        self.assertEqual(len(result['posts']), 12)
        self.assertTrue(result['has_more'])
        self.assertEqual(result['next_offset'], 36)
        self.assertEqual(self.calls[0][1], (13, 24))
        self.assertIn('LIMIT %s OFFSET %s', self.calls[0][0])

    def test_scoped_feed_and_permission_result(self):
        scope = self.scope([{'id': 8, 'page_id': 4}], role='Member')
        result = route_function('list_page_posts', scope)(page_id=4, authorization='synthetic', limit=12, offset=0)
        self.assertFalse(result['can_post'])
        self.assertEqual(result['viewer_role'], 'Member')
        self.assertFalse(result['has_more'])
        self.assertIsNone(result['next_offset'])
        self.assertEqual(self.calls[1][1], (4, 13, 0))
        self.assertIn('WHERE page_id=%s', self.calls[1][0])

    def test_missing_page_is_not_replaced_by_all_pages_feed(self):
        scope = self.scope([], exists=False)
        with self.assertRaises(HttpError) as error:
            route_function('list_page_posts', scope)(page_id=404, authorization='synthetic', limit=12, offset=0)
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(len(self.calls), 1)

    def test_real_post_permission_allows_only_publishing_roles(self):
        for role in ('Owner','Admin','Editor','Member',''):
            scope = {'_page_and_permission': lambda *args: ({'id': 4}, role)}
            result = route_function('_page_post_permission', scope)(None, 4, 7)
            self.assertEqual(result[2], role in ('Owner','Admin','Editor'))

    def test_admin_cannot_demote_existing_admin_through_add_member(self):
        from types import SimpleNamespace
        calls = []
        class Result:
            def __init__(self, row):
                self.row = row
            def fetchone(self):
                return self.row
        class Connection:
            def execute(self, sql, args=()):
                calls.append(sql)
                if 'FROM users' in sql:
                    return Result({'id': 9, 'username': 'otheradmin', 'full_name': 'Other Admin'})
                if 'SELECT role' in sql:
                    return Result({'role': 'Admin'})
                raise AssertionError('Unexpected write')
        @contextmanager
        def db():
            yield Connection()
        scope = dict(db=db, current_user=lambda auth: ({'id': 7}, None),
                     _page_and_permission=lambda *args: ({'owner_user_id': 1}, 'Admin'),
                     HTTPException=HttpError)
        with self.assertRaises(HttpError) as error:
            route_function('add_page_member', scope)(
                4, SimpleNamespace(username='otheradmin', role='Editor'), 'synthetic')
        self.assertEqual(error.exception.status_code, 403)
        self.assertFalse(any('INSERT' in sql for sql in calls))


if __name__ == '__main__':
    unittest.main()
