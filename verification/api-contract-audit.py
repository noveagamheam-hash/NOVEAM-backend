"""Compare literal frontend API calls to server route declarations without importing apps.

Dynamic concatenated paths and provider behavior still require integration tests.
"""
import ast
from pathlib import Path
import re
import sys

workspace = Path(__file__).resolve().parents[2]
routes = []
for source in (workspace / 'NOVEAM-backend/backend-python').glob('*.py'):
    if source.name.startswith('test_'):
        continue
    tree = ast.parse(source.read_text(encoding='utf-8-sig'))
    prefixes = {}
    for assignment in ast.walk(tree):
        if isinstance(assignment, ast.Assign) and isinstance(assignment.value, ast.Call) and getattr(assignment.value.func, 'id', '') == 'APIRouter':
            for keyword in assignment.value.keywords:
                if keyword.arg == 'prefix' and isinstance(keyword.value, ast.Constant):
                    for target in assignment.targets:
                        if isinstance(target, ast.Name):
                            prefixes[target.id] = keyword.value.value
    decorators = [decorator for function in ast.walk(tree)
                  if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
                  for decorator in function.decorator_list]
    for node in decorators:
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr not in ('get', 'post', 'put', 'patch', 'delete', 'websocket') or not node.args:
            continue
        value = node.args[0]
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            path = prefixes.get(getattr(node.func.value, 'id', ''), '') + value.value
            if not path.startswith('/api/'):
                continue
            pattern = re.sub(r'\{[^}]+\}', '[^/]+', path.rstrip('/'))
            routes.append(re.compile('^' + pattern + '$'))

missing = set()
checked = set()
for source in (workspace / 'NOVEAM-frontend').rglob('*'):
    if source.suffix not in ('.js', '.html') or '.git' in source.parts:
        continue
    text = source.read_text(encoding='utf-8-sig')
    text = re.sub(r'^\s*//.*$', '', text, flags=re.MULTILINE)
    # Only complete literal first arguments, excluding concatenation/templates.
    for match in re.finditer(r'''(?:fetch|api|request|noveamFetch|noveamApiUrl)\(\s*(['"])(/api/[^'"\n]*)\1\s*[,)]''', text):
        path = match[2].split('?')[0].rstrip('/')
        if path.startswith('/api/insights/'):
            continue  # Separate Node service.
        checked.add(path)
        if not any(route.fullmatch(path) for route in routes):
            missing.add((str(source.relative_to(workspace)), path))
print(f'Checked {len(checked)} literal API paths against {len(routes)} backend route declarations.')
for source, path in sorted(missing):
    print(f'UNMATCHED {source}: {path}')
sys.exit(bool(missing))
