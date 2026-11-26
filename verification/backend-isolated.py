"""Isolated source-level regressions; no packages, credentials, or database required."""
import ast
import asyncio
from collections import deque
import logging
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'backend-python'
TREE = ast.parse((ROOT / 'main.py').read_text(encoding='utf-8-sig'))

class JSONResponse:
    def __init__(self, body, status_code, headers):
        self.status = status_code
    async def __call__(self, scope, receive, send):
        await send({'type': 'http.response.start', 'status': self.status})

class BackendChecks(unittest.TestCase):
    def test_all_python_sources_parse(self):
        for source in ROOT.rglob('*.py'):
            with self.subTest(source=source.name):
                ast.parse(source.read_text(encoding='utf-8-sig'), filename=str(source))

    def test_static_routes_are_not_shadowed(self):
        routes = []
        for node in ast.walk(TREE):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                        and getattr(decorator.func.value, 'id', None) == 'app'
                        and decorator.func.attr in ('get', 'post', 'put', 'patch', 'delete')
                        and decorator.args and isinstance(decorator.args[0], ast.Constant)):
                    routes.append((node.lineno, decorator.func.attr, decorator.args[0].value))
        routes.sort()
        for index, (line, method, route) in enumerate(routes):
            if '{' not in route:
                continue
            for later, other_method, other in routes[index + 1:]:
                if method == other_method and '{' not in other:
                    self.assertIsNone(re.fullmatch(re.sub(r'\{[^}]+\}', '[^/]+', route), other),
                                      f'{line}: {route} shadows {later}: {other}')

    def test_local_frontend_cors_origins(self):
        config = next(n for n in ast.walk(TREE) if isinstance(n, ast.Call)
                      and isinstance(n.func, ast.Attribute) and n.func.attr == 'add_middleware'
                      and n.args and getattr(n.args[0], 'id', None) == 'CORSMiddleware')
        origins = ast.literal_eval(next(k.value for k in config.keywords if k.arg == 'allow_origins'))
        self.assertIn('http://localhost:5500', origins)
        self.assertIn('http://127.0.0.1:5500', origins)
        self.assertIn('https://noveam.in', origins)

    def exercise_body_limit(self, headers, chunks):
        body_class = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'BodyLimitMiddleware')
        namespace = {'JSONResponse': JSONResponse, 'NOVEAM_MAX_REQUEST_BYTES': 8,
                     'safe_log': lambda *a, **kw: None, 'logging': logging}
        exec(compile(ast.Module(body=[body_class], type_ignores=[]), 'main.py', 'exec'), namespace)
        sent, received = [], []
        messages = deque({'type': 'http.request', 'body': chunk, 'more_body': i < len(chunks)-1}
                         for i, chunk in enumerate(chunks))
        async def receive():
            return messages.popleft()
        async def send(message):
            sent.append(message)
        async def app(scope, receive, send):
            received.append(await receive())
        asyncio.run(namespace['BodyLimitMiddleware'](app)({'type': 'http', 'headers': headers}, receive, send))
        return sent, received

    def test_valid_chunked_request_replays_complete_body(self):
        sent, received = self.exercise_body_limit([], [b'abc', b'def'])
        self.assertEqual(sent, [])
        self.assertEqual(received, [{'type': 'http.request', 'body': b'abcdef', 'more_body': False}])

    def test_oversized_chunked_request_is_rejected_before_app(self):
        sent, received = self.exercise_body_limit([], [b'12345', b'67890'])
        self.assertEqual(sent[0]['status'], 413)
        self.assertEqual(received, [])

    def test_invalid_or_oversized_content_length(self):
        for value, status in [(b'bad', 400), (b'-1', 400), (b'9', 413)]:
            with self.subTest(value=value):
                sent, received = self.exercise_body_limit([(b'content-length', value)], [])
                self.assertEqual(sent[0]['status'], status)
                self.assertEqual(received, [])

if __name__ == '__main__':
    unittest.main()
