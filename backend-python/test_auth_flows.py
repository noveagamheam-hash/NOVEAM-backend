"""Auth integration checks using the guarded disposable PostgreSQL fixture.

Run with pytest test_auth_flows.py and a local NOVEAM_TEST_DATABASE_URL.
"""
from uuid import uuid4
import pytest
from test_release_blockers import backend, register


def phone():
    return '9' + str(uuid4().int).zfill(14)[-14:]


def test_formatted_phone_registers_and_logs_in_with_legacy_format(backend):
    main, client, _ = backend
    number = phone()
    formatted = '+' + number[:3] + ' (' + number[3:6] + ') ' + number[6:9] + '-' + number[9:]
    account, _, payload = register(backend, phone=formatted)
    with main.db() as conn:
        row = conn.execute('SELECT phone FROM users WHERE id=%s', (account['user']['id'],)).fetchone()
        assert row['phone'] == '+' + number
        # Existing accounts may still store formatting from an older release.
        conn.execute('UPDATE users SET phone=%s WHERE id=%s', (formatted, account['user']['id']))
    for identifier in ['+' + number, formatted, payload['email'].upper(), account['user']['username']]:
        response = client.post('/api/auth/login', json={'identifier': identifier, 'password': payload['password']})
        assert response.status_code == 200, response.text
        assert response.json()['requires_mfa_setup'] is True


def test_digits_inside_username_do_not_select_phone_account(backend):
    _, client, _ = backend
    number = phone()
    _, _, payload = register(backend, phone=number)
    response = client.post('/api/auth/login', json={'identifier': 'unknownuser' + number, 'password': payload['password']})
    assert response.status_code == 401


def test_equivalent_phone_format_cannot_register_twice(backend):
    main, client, _ = backend
    number = phone()
    account, _, payload = register(backend, phone=number)
    with main.db() as conn:
        conn.execute('UPDATE users SET phone=%s WHERE id=%s', ('(' + number[:3] + ') ' + number[3:], account['user']['id']))
    response = client.post('/api/auth/register', json={**payload, 'email': uuid4().hex + '@example.invalid', 'phone': number})
    assert response.status_code == 409


@pytest.mark.parametrize('failure', ['create_session', 'session_response'])
def test_registration_failure_does_not_leave_an_account(backend, monkeypatch, failure):
    main, client, _ = backend
    email = uuid4().hex + '@example.invalid'
    def fail(*args, **kwargs):
        raise RuntimeError('Synthetic registration failure')
    monkeypatch.setattr(main, failure, fail)
    with pytest.raises(RuntimeError, match='Synthetic registration failure'):
        client.post('/api/auth/register', json=dict(display_name='Rollback test', email=email,
                    phone=phone(), role='Patient', password='Synthetic-password-984!'))
    with main.db() as conn:
        assert conn.execute('SELECT id FROM users WHERE email=%s', (email,)).fetchone() is None


def test_same_email_prefix_allocates_different_usernames(backend):
    prefix = uuid4().hex[:12]
    first, _, _ = register(backend, email=prefix + '@first.invalid')
    second, _, _ = register(backend, email=prefix + '@second.invalid')
    assert first['user']['username'] != second['user']['username']
