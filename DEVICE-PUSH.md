# Device push notifications

The existing Web Push service delivers notifications to each browser or installed web app registered by a signed-in user. Devices opt in separately. Support is detected using secure context, Service Worker, PushManager and Notification APIs. Native Android/iOS applications and native desktop clients are not implemented in this repository; this change does not add FCM native tokens, APNs, PushKit or CallKit.

## Deployment

1. Install `backend-python/requirements.txt` in the backend environment.
2. Run `generate_push_keys.py` from `backend-python` once. Keep `.env.push` private. Configure its `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and a valid `VAPID_SUBJECT` on the server. Preserve the key pair across deployments.
3. Deploy the backend and frontend, including `/sw.js`, over HTTPS. The existing server startup initializes the subscription and delivery tables and starts the push worker.
4. Sign in on each device and enable Device notifications from Messages, Communication, Notifications or Settings. On iPhone/iPad the setup UI explains how to open the installed Home Screen app. Permission prompts only occur after pressing Enable.
5. Send a test using Settings → Manage device push → Send test. Authenticated `/api/push/status` reports server configuration, account settings, device count and queue counts.

## Behavior

- Existing notification events enqueue push transactionally for registered devices: direct/group/meeting messages, voice/video calls, posts, likes, comments, groups, pages, meeting updates and invitations.
- Incoming calls use high push urgency and a 30-second provider TTL. Before delivery, the worker verifies the call is still ringing for that recipient. Call pushes open the matching incoming-call screen; users explicitly accept or decline there. Web notifications do not provide a native incoming-call UI or guarantee device wake-up/ringing.
- Direct messages open the sender's conversation. Other activity opens the existing notification or message workspace.
- Lock-screen content describes the activity without showing message bodies, caller names or post text. Account binding prevents another signed-in account from opening an old notification.
- Existing account preferences, mute/block checks, visibility rechecks, retries and expired-subscription cleanup remain in force. A provider-accepted push is not proof the OS displayed it. Browser/OS permissions, battery settings, connectivity and platform policies determine delivery.

## Verification

Run `node --test tests/push.test.cjs tests/pwa.test.cjs tests/remediation.test.cjs` in the frontend, and `pytest test_push_backend.py` in the backend with its dependencies installed. For a release, test two signed-in users on real devices: voice/video calls, answering before queue delivery, direct messages, posts, per-device disable, logout, and account switching. Live provider delivery requires configured VAPID keys and cannot be verified by the local unit tests.
