"""FastAPI/SDK regressions with synthetic configuration and no external services.

Database-backed auth/onboarding/migration coverage remains in test_release_blockers.
"""
import importlib.util
import json
import logging
import os
from pathlib import Path
import sys
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient


@pytest.fixture(params=[False, True], ids=['api-only', 'local-frontend'])
def backend(request, monkeypatch, tmp_path):
    for name in list(os.environ):
        if name.startswith(('FIREBASE_', 'SUPABASE_', 'LIVEKIT_', 'VAPID_', 'NOVEAM_')) or name in ('DATABASE_URL', 'GOOGLE_APPLICATION_CREDENTIALS'):
            monkeypatch.delenv(name, raising=False)
    frontend = tmp_path / 'frontend'
    frontend.mkdir()
    (frontend / 'index.html').write_text('<h1>Synthetic local frontend</h1>', encoding='utf-8')
    monkeypatch.setenv('NOVEAM_FRONTEND_DIR', str(frontend))
    monkeypatch.setenv('NOVEAM_SERVE_FRONTEND', '1' if request.param else '0')
    monkeypatch.setenv('NOVEAM_MFA_KEY', Fernet.generate_key().decode())
    monkeypatch.setenv('NOVEAM_REQUIRE_HTTPS', '1')
    monkeypatch.setenv('NOVEAM_TRUST_PROXY_HTTPS', '0')
    import policy_safety
    monkeypatch.setattr(policy_safety, 'ENABLED', False)
    name = 'render_test_' + uuid4().hex
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name('main.py'))
    main = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, main)
    spec.loader.exec_module(main)
    return main, request.param


def test_http_liveness_and_readiness_do_not_require_frontend_or_database(backend):
    main, local = backend
    client = TestClient(main.app, base_url='http://probe.invalid')
    try:
        for method in (client.get, client.head):
            assert method('/health').status_code == 200
            response = method('/ready')
            assert response.status_code == 503
            assert response.headers['cache-control'] == 'no-store'
        assert client.get('/health').json() == {'status': 'ok'}
        assert client.get('/ready').json() == {'status': 'unavailable'}
        assert client.get('/api/roles').status_code == 426
    finally:
        client.close()


def test_routes_cors_and_security(backend, monkeypatch):
    main, local = backend
    # No context manager: application lifespan/external workers are not started.
    client = TestClient(main.app, base_url='https://backend.invalid')
    try:
        root = client.get('/')
        assert root.status_code == 200
        assert ('Synthetic local frontend' in root.text) is local
        assert client.head('/').status_code == 200
        assert client.head('/').content == b''
        assert client.get('/api/roles').status_code == 200
        assert client.get('/api/unknown-render-route').status_code == 404
        assert client.get('/api/users/me').status_code == 401
        assert client.get('/api/communication/livekit/status').status_code == 401
        preflight = dict(Origin='https://noveam.in', **{'Access-Control-Request-Method': 'POST',
                         'Access-Control-Request-Headers': 'authorization,content-type'})
        allowed = client.options('/api/auth/login', headers=preflight)
        assert allowed.status_code == 200
        assert allowed.headers['access-control-allow-origin'] == 'https://noveam.in'
        denied = client.options('/api/auth/login', headers={**preflight, 'Origin': 'https://untrusted.invalid'})
        assert denied.status_code == 400
        assert 'access-control-allow-origin' not in denied.headers
        assert root.headers['x-content-type-options'] == 'nosniff'
        monkeypatch.setattr(main, 'startup_complete', True)
        monkeypatch.setattr(main, 'database_ready', lambda: True)
        assert client.get('/ready').status_code == 200
        monkeypatch.setenv('NOVEAM_FIREBASE_REQUIRED', '1')
        assert client.get('/ready').status_code == 503
        monkeypatch.setattr(main, 'firebase_initialized', True)
        assert client.get('/ready').status_code == 200
        monkeypatch.setattr(main, 'database_ready', lambda: False)
        assert client.get('/ready').status_code == 503
        monkeypatch.setattr(main, 'database_ready', lambda: True)
        monkeypatch.setenv('NOVEAM_MFA_KEY', 'invalid')
        assert client.get('/ready').status_code == 503
    finally:
        client.close()


def test_optional_livekit_failure_is_scoped_to_media(backend, monkeypatch):
    main, _ = backend
    monkeypatch.setattr(main, 'current_user', lambda authorization: ({'id': 1}, 'synthetic-token'))
    monkeypatch.setattr(main, 'livekit_api', None)
    client = TestClient(main.app, base_url='https://backend.invalid')
    try:
        status = client.get('/api/communication/livekit/status')
        assert status.status_code == 200
        assert status.json()['configured'] is False
        assert status.json()['server_url'] == ''
        assert client.post('/api/communication/livekit/token', json={'meeting_id': 1}).status_code == 503
        assert client.get('/health').status_code == 200
        assert client.get('/api/roles').status_code == 200
        monkeypatch.setattr(main, 'livekit_api', object())
        monkeypatch.setattr(main, 'LIVEKIT_URL', 'https://invalid-websocket.invalid')
        monkeypatch.setattr(main, 'LIVEKIT_API_KEY', 'synthetic')
        monkeypatch.setattr(main, 'LIVEKIT_API_SECRET', 'synthetic')
        assert client.get('/api/communication/livekit/status').json()['configured'] is False
        assert client.post('/api/communication/livekit/token', json={'meeting_id': 1}).status_code == 503
    finally:
        client.close()


def test_lifespan_state(backend, monkeypatch):
    main, _ = backend
    calls = []
    monkeypatch.setattr(main, 'initialize_database', lambda: calls.append('schema'))
    monkeypatch.setattr(main, 'initialize_push_database', lambda db: calls.append('push'))
    monkeypatch.setattr(main, 'initialize_firebase', lambda: calls.append('firebase'))
    monkeypatch.setattr(main, 'database_ready', lambda: True)
    async def worker(db):
        import asyncio
        await asyncio.Event().wait()
    monkeypatch.setattr(main, 'push_worker', worker)
    with TestClient(main.app, base_url='https://backend.invalid') as client:
        assert main.startup_complete is True
        assert calls == ['schema', 'push', 'firebase']
        assert client.get('/ready').status_code == 200
    assert main.startup_complete is False


def test_database_readiness_probe_caches_and_sanitizes(backend, monkeypatch, caplog):
    main, _ = backend
    monkeypatch.setattr(main, 'DATABASE_URL', 'synthetic-not-a-real-dsn')
    calls = []
    def fail(*args, **kwargs):
        calls.append(kwargs)
        raise ValueError('secret-database-details')
    monkeypatch.setattr(main.psycopg, 'connect', fail)
    with caplog.at_level(logging.WARNING, logger='noveam.backend'):
        assert main.database_ready() is False
        assert main.database_ready() is False
    assert len(calls) == 1
    assert calls[0]['connect_timeout'] == 2
    assert 'secret-database-details' not in caplog.text


def test_firebase_sdk_accepts_synthetic_certificate_offline(backend, monkeypatch):
    main, _ = backend
    import firebase_admin
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    assert not firebase_admin._apps, 'Use a clean test process; never replace a configured app'
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    monkeypatch.setenv('FIREBASE_SERVICE_ACCOUNT_JSON', json.dumps(dict(
        type='service_account', project_id='synthetic-project',
        client_email='synthetic@example.invalid', private_key=pem.replace('\n', '\\n'))))
    try:
        main.initialize_firebase()
        assert main.firebase_initialized is True
        assert main.firestore_db is not None
        main.initialize_firebase()  # Existing default app is reused.
        assert len(firebase_admin._apps) == 1
    finally:
        if firebase_admin._apps:
            firebase_admin.delete_app(firebase_admin.get_app())


def test_firebase_sdk_rejects_bad_key_without_logging_it(backend, monkeypatch, caplog):
    main, _ = backend
    monkeypatch.setenv('FIREBASE_SERVICE_ACCOUNT_JSON', json.dumps(dict(
        type='service_account', project_id='synthetic-project', client_email='synthetic@example.invalid',
        private_key='-----BEGIN PRIVATE KEY-----\nsecret-invalid-key\n-----END PRIVATE KEY-----')))
    with caplog.at_level(logging.WARNING, logger='noveam.backend'):
        main.initialize_firebase()
    assert main.firebase_initialized is False
    assert main.firestore_db is None
    assert 'invalid_service_account_certificate' in caplog.text
    assert 'secret-invalid-key' not in caplog.text
