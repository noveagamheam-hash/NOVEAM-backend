"""Discovery defaults through real onboarding; use the guarded local DB fixture."""
from pathlib import Path
import pytest
from test_release_blockers import backend, register, agree, enable_mfa, progress


@pytest.mark.parametrize('preferences', [{}, {'language': 'en', 'reduced_motion': True}])
@pytest.mark.parametrize('visibility', [None, 'private', 'connections', 'public'])
def test_completed_accounts_default_public_and_preserve_saved_visibility(backend, preferences, visibility):
    main, client, _ = backend
    account, enrollment, _ = register(backend)
    agree(backend, account, enrollment)
    headers = enable_mfa(backend, enrollment)
    uid = account['user']['id']
    if visibility is not None:
        with main.db() as conn:
            conn.execute(
                "INSERT INTO user_settings(user_id,profile_visibility,updated_at) VALUES(%s,%s,'test')",
                (uid, visibility),
            )
    state = client.get('/api/onboarding/me', headers=headers).json()
    for wizard in range(1, 7):
        state = progress(backend, headers, wizard, state)
    if preferences:
        result = client.patch('/api/onboarding/me', headers=headers, json={
            'revision': state['revision'], 'step': 3, 'wizard_step': 6,
            'display_name': state['display_name'], 'preferences': preferences,
        })
        assert result.status_code == 200, result.text
        state = result.json()
    complete = client.post('/api/onboarding/complete', headers=headers, json={'revision': state['revision']})
    assert complete.status_code == 200, complete.text
    settings = client.get('/api/settings/me', headers=headers)
    assert settings.status_code == 200, settings.text
    assert settings.json()['profile_visibility'] == (visibility or 'public')
    for key, value in preferences.items():
        assert settings.json()[key] == value

    # Neither a repeated finish nor a legacy theme-only save publishes a private profile.
    assert client.patch('/api/settings/me', headers=headers, json={'profile_visibility': 'private'}).status_code == 200
    assert client.post('/api/onboarding/complete', headers=headers, json={'revision': state['revision']}).status_code == 200
    assert client.put('/api/settings/me', headers=headers, json={'theme': 'dark'}).status_code == 200
    assert client.get('/api/settings/me', headers=headers).json()['profile_visibility'] == 'private'


def test_database_default_migration_is_repeatable_and_retains_existing_choices(backend):
    main, _, _ = backend
    migration = (Path(__file__).parent / 'migrations/019_discoverable_profile_default.sql').read_text()
    with main.db() as conn:
        existing = conn.execute('SELECT user_id,profile_visibility FROM user_settings ORDER BY user_id').fetchall()
        conn.execute(migration)
        conn.execute(migration)
        assert conn.execute('SELECT user_id,profile_visibility FROM user_settings ORDER BY user_id').fetchall() == existing
        default = conn.execute("""SELECT column_default FROM information_schema.columns
            WHERE table_schema=current_schema() AND table_name='user_settings'
            AND column_name='profile_visibility'""").fetchone()
        assert "'public'" in default['column_default']
    assert main.UserSettingsUpdate().profile_visibility == 'public'
    assert main.UserSettingsPatch().profile_visibility == 'public'
    assert main.serialize_user_settings(None)['profile_visibility'] == 'public'
