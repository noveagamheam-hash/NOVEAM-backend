"""Actual lifespan/migration/readiness test using the guarded local DB fixture.

Requires NOVEAM_TEST_DATABASE_URL on loopback, database noveam_release_test.
No provider calls; only the existing randomly named fixture schemas are modified.
"""
import asyncio

from fastapi.testclient import TestClient
from test_release_blockers import backend


def test_real_startup_repeats_migrations_without_rewriting_identity_catalog(backend, monkeypatch):
    main, _, _ = backend
    monkeypatch.setenv('NOVEAM_FIREBASE_REQUIRED', '0')
    monkeypatch.setattr(main, 'initialize_firebase', lambda: None)

    async def idle_worker(db):
        await asyncio.Event().wait()
    monkeypatch.setattr(main, 'push_worker', idle_worker)
    with main.db() as conn:
        before = conn.execute('SELECT * FROM professional_categories ORDER BY id').fetchall()
    with TestClient(main.app) as client:
        assert main.startup_complete is True
        assert client.get('/health').status_code == 200
        assert client.get('/ready').status_code == 200
        assert client.head('/ready').status_code == 200
        assert client.get('/api/health').status_code == 200
        with main.db() as conn:
            assert conn.execute('SELECT * FROM professional_categories ORDER BY id').fetchall() == before
            assert conn.execute('SELECT count(*) FROM user_professional_identity').fetchone()['count'] == 0
    assert main.startup_complete is False
