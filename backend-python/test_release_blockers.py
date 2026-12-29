"""Real FastAPI + disposable PostgreSQL regression tests. No production services.

NOVEAM_TEST_DATABASE_URL must point to a loopback database named noveam_release_test.
Each parametrized fixture uses its own random schema and removes only that schema.
"""
import importlib.util
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

ROOT = Path(__file__).parent


@pytest.fixture(scope='module', params=[False, True], ids=['without-policy', 'with-policy'])
def backend(request, tmp_path_factory):
    dsn = os.getenv('NOVEAM_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('Set a disposable local NOVEAM_TEST_DATABASE_URL')
    options = conninfo_to_dict(dsn)
    assert options.get('host') in ('localhost', '127.0.0.1', '::1')
    assert options.get('dbname') == 'noveam_release_test', 'Never run against an existing application database'
    import policy_safety as safety
    from professional_identity import initialize_professional_identity
    policy = request.param
    schema = 'release_test_' + uuid4().hex
    uploads = tmp_path_factory.mktemp('release-uploads')
    with pytest.MonkeyPatch.context() as patch:
        for name in list(os.environ):
            if name.startswith(('FIREBASE_', 'SUPABASE_', 'VAPID_', 'NOVEAM_SMTP_', 'LIVEKIT_')):
                patch.delenv(name, raising=False)
        patch.setenv('DATABASE_URL', '')
        patch.setenv('NOVEAM_UPLOAD_DIR', str(uploads))
        patch.setenv('NOVEAM_MFA_KEY', Fernet.generate_key().decode())
        patch.setenv('NOVEAM_REQUIRE_HTTPS', '0')
        patch.setenv('NOVEAM_TURNSTILE_SITE_KEY', '')
        patch.setenv('NOVEAM_TURNSTILE_SECRET_KEY', '')
        patch.setattr(safety, 'ENABLED', policy)
        patch.setattr(safety, 'STAGING', True)
        patch.setattr(safety, 'ENFORCE', False)
        patch.setattr(safety, 'OBSERVE', False)
        name = 'noveam_release_' + uuid4().hex
        spec = importlib.util.spec_from_file_location(name, ROOT / 'main.py')
        main = importlib.util.module_from_spec(spec)
        sys.modules[name] = main
        spec.loader.exec_module(main)
        with psycopg.connect(dsn, autocommit=True) as admin:
            admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
            try:
                main.DATABASE_URL = make_conninfo(dsn, options=f'-c search_path={schema}')
                safety.ENABLED = False
                main.initialize_database()
                initialize_professional_identity(main.db)  # Migration must be repeatable.
                with main.db() as conn:
                    # Test-only policy fixture: production policy/catalog data is never used.
                    conn.execute('''
                        CREATE TABLE policy_versions(version text PRIMARY KEY,digest text,catalog jsonb);
                        CREATE TABLE policy_acceptances(user_id integer,version text,digest text,
                            accepted_at timestamptz DEFAULT now(),PRIMARY KEY(user_id,version));
                        CREATE TABLE safety_audit_events(id integer GENERATED ALWAYS AS IDENTITY,
                            actor_id integer,event text,resource_id integer,created_at timestamptz DEFAULT now());
                        INSERT INTO professional_categories(id,name) VALUES
                            (101,'Cinema & Television'),(201,'Technology');
                        INSERT INTO professional_subcategories(id,category_id,name) VALUES
                            (102,101,'Editing'),(202,201,'Software');
                        INSERT INTO cinema_industries(id,name) VALUES(103,'Test industry');
                    ''')
                    safety.publish_catalog(conn, ROOT / 'policy_catalog.v1.6.staging.json', staging=True)
                safety.ENABLED = policy
                client = TestClient(main.app)  # Lifespan intentionally not run: no external service init/push worker.
                yield main, client, policy
                client.close()
            finally:
                assert schema.startswith('release_test_') and len(schema) == len('release_test_') + 32
                admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
                sys.modules.pop(name, None)


def register(backend, **extra):
    main, client, policy = backend
    label = uuid4().hex[:16]
    payload = dict(display_name='Synthetic account', email=label+'@example.invalid',
                   phone='900'+str(int(label,16)).zfill(12)[-12:], role='Patient', password='Synthetic-password-984!')
    response = client.post('/api/auth/register', json={**payload, **extra})
    assert response.status_code == 201, response.text
    data = response.json()
    return data, {'Authorization': 'Bearer '+data['token']}, payload


def agree(backend, account, headers):
    main, client, policy = backend
    if policy:
        response = client.get('/api/v1/policies/status', headers=headers)
        assert response.status_code == 200, response.text
        state = response.json()
        assert client.post('/api/v1/policies/accept', headers=headers,
                           json=dict(version=state['version'], digest=state['digest'], accepted=True)).status_code == 200


def enable_mfa(backend, headers):
    main, client, _ = backend
    setup = client.post('/api/auth/2fa/setup', headers=headers)
    assert setup.status_code == 200, setup.text
    response = client.post('/api/auth/2fa/enable', headers=headers,
                           json={'code': main._totp_code(setup.json()['secret']), 'remember': False})
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data['recovery_codes']) == 10
    return {'Authorization': 'Bearer '+data['token']}


def progress(backend, headers, wizard, state):
    _, client, _ = backend
    response = client.patch('/api/onboarding/me', headers=headers,
                            json=dict(revision=state['revision'], step=min(3,wizard-1), wizard_step=wizard,
                                      display_name='Saved draft name', bio='Preserved biography', interests=['Learning']))
    assert response.status_code == 200, response.text
    return response.json()


def test_enrollment_rules_mfa_onboarding_and_protected_routes(backend):
    main, client, policy = backend
    account, enrollment, _ = register(backend)
    assert account['requires_mfa_setup'] is True
    assert client.get('/api/profiles/me', headers=enrollment).status_code == 403
    assert client.get('/api/v1/policies/status').status_code in (401,404)
    if policy:
        blocked = client.get('/api/onboarding/me', headers=enrollment)
        assert blocked.status_code == 428 and blocked.json()['detail']['code'] == 'RULES_ACCEPTANCE_REQUIRED'
    agree(backend, account, enrollment)
    loaded = client.get('/api/onboarding/me', headers=enrollment)
    assert loaded.status_code == 200
    assert loaded.headers['cache-control'] == 'no-store'
    state = loaded.json()
    assert state['mfa_verified'] is False
    for wizard in (2,3,4):
        state = progress(backend,enrollment,wizard,state)
    blocked = client.patch('/api/onboarding/me', headers=enrollment,
                          json=dict(revision=state['revision'],step=3,wizard_step=5,display_name='Blocked'))
    assert blocked.status_code == 403
    assert client.post('/api/onboarding/complete',headers=enrollment,json={'revision':state['revision']}).status_code == 403
    verified = enable_mfa(backend,enrollment)
    assert client.get('/api/auth/2fa/status',headers=enrollment).status_code == 401
    resumed = client.get('/api/onboarding/me',headers=verified).json()
    assert resumed['mfa_verified'] is True
    assert resumed['revision'] == state['revision'] and resumed['bio'] == 'Preserved biography'
    assert client.get('/api/profiles/me',headers=verified).status_code == 428
    assert client.post('/api/onboarding/complete',headers=verified,json={'revision':state['revision'],'skip':True}).status_code == 422
    for wizard in (5,6):
        state = progress(backend,verified,wizard,state)
    done = client.post('/api/onboarding/complete',headers=verified,json={'revision':state['revision']})
    assert done.status_code == 200 and done.json()['completed'] is True
    assert client.get('/api/profiles/me',headers=verified).status_code == 200
    assert client.get('/api/posts',headers=verified).status_code == 200
    assert client.post('/api/auth/logout',headers=verified).status_code == 200
    assert client.get('/api/users/me',headers=verified).status_code == 401


def test_progress_conflicts_and_existing_completed_records_survive(backend):
    main, client, _ = backend
    account, enrollment, _ = register(backend)
    agree(backend,account,enrollment)
    state = client.get('/api/onboarding/me',headers=enrollment).json()
    saved = progress(backend,enrollment,3,state)
    conflict = client.patch('/api/onboarding/me',headers=enrollment,
                            json=dict(revision=state['revision'],step=2,wizard_step=3,display_name='stale'))
    assert conflict.status_code == 409
    verified = enable_mfa(backend,enrollment)
    with main.db() as conn:
        conn.execute('UPDATE user_onboarding SET completed_at=now(),step=3,wizard_step=NULL WHERE user_id=%s',(account['user']['id'],))
    main.initialize_professional_identity(main.db)
    resumed = client.get('/api/onboarding/me',headers=verified).json()
    assert resumed['completed'] is True and resumed['bio'] == saved['bio'] and resumed['revision'] == saved['revision']
    assert client.get('/api/profiles/me',headers=verified).status_code == 200


def test_professional_identity_roundtrip_and_registration_compatibility(backend):
    main, client, _ = backend
    identity = dict(professional_category_id=101,professional_subcategory_id=102,cinema_industry_id=103)
    account, headers, _ = register(backend,**identity)
    for field,value in identity.items():
        assert account['user'][field] == value
    agree(backend,account,headers)
    verified = enable_mfa(backend,headers)
    assert {field:client.get('/api/users/me',headers=verified).json()[field] for field in identity} == identity
    with main.db() as conn:
        saved = conn.execute('SELECT * FROM user_professional_identity WHERE user_id=%s',(account['user']['id'],)).fetchone()
        assert {field:saved[field] for field in identity} == identity
    main.initialize_professional_identity(main.db)
    legacy, _, _ = register(backend)
    assert all(legacy['user'][field] is None for field in identity)
    with main.db() as conn:
        assert conn.execute('SELECT count(*) n FROM user_professional_identity WHERE user_id=%s',(legacy['user']['id'],)).fetchone()['n'] == 0
        assert main.read_identity(conn,account['user']['id']) == identity


@pytest.mark.parametrize('bad',[
    {'professional_category_id':999}, {'professional_category_id':-1}, {'professional_category_id':True},
    {'professional_category_id':'101'}, {'professional_subcategory_id':102},
    {'professional_category_id':201,'professional_subcategory_id':102},
    {'professional_category_id':201,'cinema_industry_id':103},
    {'professional_category_id':101,'cinema_industry_id':999},
])
def test_invalid_professional_identity_is_rejected_atomically(backend,bad):
    main,client,_ = backend
    label=uuid4().hex
    with main.db() as conn:
        before=conn.execute('SELECT count(*) n FROM users').fetchone()['n']
    response=client.post('/api/auth/register',json=dict(display_name='Invalid',email=label+'@example.invalid',phone='900'+str(int(label,16)).zfill(12)[-12:],role='Patient',password='Synthetic-password',**bad))
    assert response.status_code == 422,response.text
    with main.db() as conn:
        assert conn.execute('SELECT count(*) n FROM users').fetchone()['n'] == before


def test_frontend_transport_against_real_loopback_backend(backend):
    main,client,_ = backend
    script=os.getenv('NOVEAM_FRONTEND_FLOW_SCRIPT')
    if not script:
        pytest.skip('Set NOVEAM_FRONTEND_FLOW_SCRIPT for the real frontend HTTP test')
    import uvicorn
    sock=socket.socket()
    sock.bind(('127.0.0.1',0))
    port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(main.app,host='127.0.0.1',port=port,lifespan='off',log_level='error'))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        assert server.started
        result=subprocess.run(['node',script],capture_output=True,text=True,timeout=45,
                              env={**os.environ,'NOVEAM_TEST_API_ORIGIN':f'http://127.0.0.1:{port}'})
        assert result.returncode == 0,result.stdout+result.stderr
        print(result.stdout.strip())
    finally:
        server.should_exit=True
        thread.join(timeout=10)
        sock.close()


def test_expired_enrollment_tokens_and_unverified_safety_requests_are_rejected(backend):
    from datetime import datetime, timedelta, timezone
    main,client,policy=backend
    account,headers,_=register(backend)
    assert client.get('/api/onboarding/me').status_code == 401
    agree(backend,account,headers)
    if policy:
        report=client.post('/api/v1/safety/reports',headers=headers,json={'subject_id':account['user']['id'],'reason':'Synthetic test'})
        assert report.status_code == 403
    with main.db() as conn:
        conn.execute('UPDATE sessions SET expires_at=%s WHERE user_id=%s',
                     ((datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),account['user']['id']))
    assert client.get('/api/onboarding/me',headers=headers).status_code == 401
    assert client.get('/api/auth/2fa/status',headers=headers).status_code == 401
    if policy:
        assert client.get('/api/v1/policies/status',headers=headers).status_code == 401


def test_inactive_catalog_and_unreviewed_legacy_draft_cannot_bypass_requirements(backend):
    main,client,_=backend
    with main.db() as conn:
        conn.execute('UPDATE professional_categories SET is_active=FALSE WHERE id=201')
    try:
        response=client.post('/api/auth/register',json=dict(display_name='Inactive category',email=uuid4().hex+'@example.invalid',phone='900'+str(uuid4().int)[-12:],role='Patient',password='Synthetic-password',professional_category_id=201))
        assert response.status_code == 422
    finally:
        with main.db() as conn:
            conn.execute('UPDATE professional_categories SET is_active=TRUE WHERE id=201')
    account,headers,_=register(backend)
    agree(backend,account,headers)
    verified=enable_mfa(backend,headers)
    state=client.get('/api/onboarding/me',headers=verified).json()
    with main.db() as conn:
        conn.execute('UPDATE user_onboarding SET step=3,wizard_step=NULL WHERE user_id=%s',(account['user']['id'],))
    assert client.post('/api/onboarding/complete',headers=verified,json={'revision':state['revision'],'skip':True}).status_code == 422
    assert client.get('/api/profiles/me',headers=verified).status_code == 428
