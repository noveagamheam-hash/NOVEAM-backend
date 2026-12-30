"""Directory query and authenticated route contract without a live database."""
import ast
from pathlib import Path
from contextlib import contextmanager
from typing import Optional, Literal
from page_directory import directory_query, PAGE_GROUPS


def test_literal_search_and_owner_scope():
    sql, args = directory_query(7, True, q="  50%_\\  ", limit=24, offset=24)
    assert "owner_user_id=%s" in sql and "location ILIKE %s" in sql
    assert args == [7] + ["%50\\%\\_\\\\%"] * 4 + [25, 24]
    assert "50%" not in sql


def test_group_filter_is_parameterized():
    sql, args = directory_query(7, page_group="Institute")
    assert "page_type IN" in sql
    assert args[:-2] == PAGE_GROUPS["Institute"]
    sql, args = directory_query(7, page_group="Other")
    assert "page_type NOT IN" in sql
    assert "Company" in args


def test_route_pagination_validation_and_serialization():
    from fastapi import FastAPI, Query, Header
    from fastapi.testclient import TestClient
    tree = ast.parse((Path(__file__).parent / "main.py").read_text(encoding="utf-8"))
    route = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "list_organization_pages")
    route.decorator_list = []
    calls = []
    class Result:
        def fetchall(self):
            return [{"id": n} for n in range(25)]
    class Connection:
        def execute(self, sql, args):
            calls.append((sql, args))
            return Result()
    @contextmanager
    def db():
        yield Connection()
    scope = dict(Optional=Optional, Literal=Literal, Query=Query, Header=Header,
                 current_user=lambda auth: ({"id": 7}, None), db=db,
                 serialize_org_page=lambda row, viewer: row)
    exec(compile(ast.Module(body=[route], type_ignores=[]), "directory_route", "exec"), scope)
    app = FastAPI()
    app.get("/api/pages")(scope[route.name])
    client = TestClient(app)
    result = client.get("/api/pages?limit=24&offset=48&mine=true&q=design&page_group=Company")
    assert result.status_code == 200
    assert len(result.json()["pages"]) == 24
    assert result.json()["has_more"] is True
    assert result.json()["next_offset"] == 72
    assert calls[0][1][0] == 7 and calls[0][1][-2:] == [25, 48]
    for query in ["limit=0", "limit=301", "offset=-1", "page_group=invalid", "q=" + "x" * 201]:
        assert client.get("/api/pages?" + query).status_code == 422
    result = client.get("/api/pages")
    assert result.json()["has_more"] is False
    assert result.json()["next_offset"] is None


def test_route_body_without_runtime():
    """Execute the actual route body with a disposable in-memory connection."""
    tree = ast.parse((Path(__file__).parent / "main.py").read_text(encoding="utf-8"))
    route = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "list_organization_pages")
    route.decorator_list = []
    route.args.defaults = []
    for arg in route.args.args:
        arg.annotation = None
    calls = []
    rows = [{"id": n} for n in range(25)]
    class Result:
        def fetchall(self):
            return rows
    class Connection:
        def execute(self, sql, args):
            calls.append((sql, args))
            return Result()
    @contextmanager
    def db():
        yield Connection()
    scope = dict(current_user=lambda auth: ({"id": 7}, None), db=db,
                 serialize_org_page=lambda row, viewer: {**row, "viewer": viewer})
    exec(compile(ast.Module(body=[route], type_ignores=[]), "directory_route", "exec"), scope)
    result = scope[route.name](page_type=None, mine=True, managed=False, page_group="Company",
                               q="design", limit=24, offset=48, authorization="synthetic")
    assert len(result["pages"]) == 24 and result["has_more"] is True
    assert result["next_offset"] == 72
    assert all(p["viewer"] == 7 for p in result["pages"])
    assert calls[0][1][0] == 7 and calls[0][1][-2:] == [25, 48]
    rows.clear()
    result = scope[route.name](page_type=None, mine=False, managed=False, page_group=None,
                               q="", limit=24, offset=0, authorization="synthetic")
    assert result == {"pages": [], "has_more": False, "next_offset": None}


if __name__ == "__main__":
    test_literal_search_and_owner_scope()
    test_group_filter_is_parameterized()
    test_route_body_without_runtime()
    for limit, offset in [(0, 0), (301, 0), (24, -1), (24, 100001)]:
        try:
            directory_query(7, limit=limit, offset=offset)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid pagination accepted")
    print("Directory query checks passed: literal search, owner scope, groups, pagination bounds, route serialization and empty results.")
