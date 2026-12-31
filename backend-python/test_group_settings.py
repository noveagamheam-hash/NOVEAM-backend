"""Run actual group settings route bodies with a controlled database stub."""
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from test_page_account import route_function, HttpError


class GroupSettingsTests(unittest.TestCase):
    def scope(self, role='owner', target='member', user_id=1):
        self.calls = []
        group = {'id': 4, 'owner_user_id': 1, 'name': 'Creative Circle',
                 'description': 'Ideas', 'privacy': 'public'}
        class Result:
            def fetchone(self):
                return group
        class Connection:
            def execute(inner, sql, args=()):
                self.calls.append((sql, args))
                return Result()
        @contextmanager
        def db():
            yield Connection()
        return dict(db=db, current_user=lambda auth: ({'id': user_id}, None),
                    _group_access=lambda *args: (group, role),
                    _group_role=lambda *args: target,
                    _group_json=lambda conn, value, uid: dict(value),
                    audit=lambda *args: None, HTTPException=HttpError)

    def test_only_owner_admin_can_update(self):
        payload = SimpleNamespace(name='New name', description='Updated', privacy='private')
        for role in ('owner', 'admin', 'moderator', 'member', None):
            with self.subTest(role=role):
                scope = self.scope(role)
                update = route_function('update_group_settings', scope)
                response = SimpleNamespace(headers={})
                if role in ('owner', 'admin'):
                    update(4, payload, response, 'synthetic')
                    self.assertEqual(self.calls[0][1], ('New name', 'Updated', 'private', 4))
                    self.assertEqual(response.headers['Cache-Control'], 'no-store')
                else:
                    with self.assertRaises(HttpError) as error:
                        update(4, payload, response, 'synthetic')
                    self.assertEqual(error.exception.status_code, 403)
                    self.assertEqual(self.calls, [])

    def test_deletion_requires_actual_owner_identity(self):
        for uid in (1, 7):
            scope = self.scope('owner', user_id=uid)
            delete = route_function('delete_group', scope)
            if uid == 1:
                delete(4, 'synthetic')
                self.assertEqual(self.calls[0][1], (4,))
            else:
                with self.assertRaises(HttpError) as error:
                    delete(4, 'synthetic')
                self.assertEqual(error.exception.status_code, 403)
                self.assertEqual(self.calls, [])

    def test_member_removal_permission_matrix(self):
        for actor in ('owner', 'admin', 'moderator', 'member', None):
            for target in ('owner', 'admin', 'moderator', 'member', None):
                with self.subTest(actor=actor, target=target):
                    scope = self.scope(actor, target)
                    remove = route_function('remove_group_member', scope)
                    allowed = actor in ('owner', 'admin') and target in ('admin', 'moderator', 'member') and (target != 'admin' or actor == 'owner')
                    if allowed:
                        remove(4, 9, 'synthetic')
                        self.assertEqual(len(self.calls), 2)
                        self.assertTrue(all(args == (4, 9) for _, args in self.calls))
                    else:
                        with self.assertRaises(HttpError):
                            remove(4, 9, 'synthetic')
                        self.assertEqual(self.calls, [])

    def test_owner_identity_protected_even_with_inconsistent_role(self):
        scope = self.scope('owner', 'member')
        with self.assertRaises(HttpError):
            route_function('remove_group_member', scope)(4, 1, 'synthetic')
        self.assertEqual(self.calls, [])

    def test_missing_group_remains_404(self):
        scope = self.scope()
        def missing(*args):
            raise HttpError(404, 'Group not found')
        scope['_group_access'] = missing
        with self.assertRaises(HttpError) as error:
            route_function('delete_group', scope)(404, 'synthetic')
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
