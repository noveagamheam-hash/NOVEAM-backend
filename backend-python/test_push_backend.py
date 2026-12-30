from push_backend import notification_payload, still_allowed


def test_video_call_destination():
    payload = notification_payload(dict(id=1, user_id=42, notification_id=8,
                                        type='INCOMING_CALL', call_type='video', target_id=7))
    assert payload['url'] == '/incoming-call.html?meeting_id=7'
    assert payload['call_type'] == 'video'
    assert payload['tag'] == 'noveam-call-7'
    assert payload['require_interaction']


def test_message_destination():
    payload = notification_payload(dict(id=1, user_id=42, notification_id=8,
                                        type='NEW_MESSAGE', actor_user_id=12))
    assert payload['url'] == '/messages.html?user_id=12'
    assert not payload['require_interaction']


def test_finished_call_is_suppressed():
    class Result:
        def fetchone(self):
            return None

    class Connection:
        def execute(self, query, params):
            return Result()

    assert not still_allowed(Connection(), dict(type='INCOMING_CALL', user_id=42,
                                                actor_user_id=12, target_id=7))
