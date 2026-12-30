# Device push notifications

The existing Web Push service delivers notifications to each browser or installed web app registered by a signed-in user. Devices opt in separately. Support is detected using secure context, Service Worker, PushManager and Notification APIs. Native Android/iOS applications and native desktop clients are not implemented in this repository; this change does not add FCM native tokens, APNs, PushKit or CallKit.

## Deployment

1. Install `backend-python/requirements.txt` in the backend environment.
2. Keep the existing private `backend-python/.env.push` file. For a new installation without keys, run `python generate_push_keys.py --subject https://noveam.in` from `backend-python` once. The command refuses to overwrite an existing file. Configure its `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and `VAPID_SUBJECT` on the server. Preserve the key pair across deployments.
3. Deploy the backend and frontend, including `/sw.js`, over HTTPS. The existing server startup initializes the subscription and delivery tables and starts the push worker.
4. Sign in on each device and enable Device notifications from Messages, Communication, Notifications or Settings. On iPhone/iPad the setup UI explains how to open the installed Home Screen app. Permission prompts only occur after pressing Enable.
5. Send a test using Settings → Manage device push → Send test. Authenticated `/api/push/status` reports server configuration, account settings, device count and queue counts.

## VAPID configuration

The private file prepared locally contains a matching P-256 key pair and `VAPID_SUBJECT=https://noveam.in`. It is excluded by the backend's `.env.*` ignore rule. Never upload this file to the frontend or commit its contents. If production already has a VAPID pair, preserve that pair instead of replacing it with the local pair: existing device subscriptions are bound to their application server key.

`start-backend.bat` selects the local file using `VAPID_ENV_FILE`. For another local launcher, set `VAPID_ENV_FILE` to the file's absolute path before starting Uvicorn. File loading is explicit; the server does not search the current working directory for secrets. If any of the three VAPID variables exists in the process environment, all three must be supplied there; the server never fills missing environment keys from a file.

For the existing Render backend, copy the three assignments from the private file into that service's environment settings, preserving any existing working key pair. Alternatively, provide the file as a backend secret file and set `VAPID_ENV_FILE` to its mounted absolute path. Do not set both sources. No Render settings or deployment were changed by the local setup.

After installing the backend requirements, validate a file without displaying key values:

```powershell
python generate_push_keys.py --check --env-file .env.push
```

To validate the actual process environment or the file selected by `VAPID_ENV_FILE`:

```powershell
python generate_push_keys.py --check
```

The validator checks the contact URL/address, public key encoding, private key type and key-pair match. Public `/api/push/config` returns only whether push is enabled and the public key. Authenticated `/api/push/status` also returns a sanitized `configuration_status`, such as `ready`, `not_configured`, `incomplete_configuration`, `invalid_subject`, `key_pair_mismatch`, `invalid_key_material`, `secret_file_unreadable`, or `missing_crypto_dependency`. The worker logs the same sanitized reason at startup if push is unavailable.

The local key pair was independently checked using Node's built-in crypto module, including a signing round-trip. The Python configuration suite has 12 passing tests and four key-validation tests that require `cryptography`. That dependency is not installed in the local backend environment, and package download was blocked by network restrictions. Production activation and live push delivery remain unverified.

References: [Render environment and secret files](https://render.com/docs/configure-environment-variables), [py-vapid key loading](https://github.com/web-push-libs/vapid/blob/main/python/py_vapid/__init__.py).

## Behavior

- Existing notification events enqueue push transactionally for registered devices: direct/group/meeting messages, voice/video calls, posts, likes, comments, groups, pages, meeting updates and invitations.
- Incoming calls use high push urgency and a 30-second provider TTL. Before delivery, the worker verifies the call is still ringing for that recipient. Call pushes open the matching incoming-call screen; users explicitly accept or decline there. Web notifications do not provide a native incoming-call UI or guarantee device wake-up/ringing.
- Direct messages open the sender's conversation. Other activity opens the existing notification or message workspace.
- Lock-screen content describes the activity without showing message bodies, caller names or post text. Account binding prevents another signed-in account from opening an old notification.
- Existing account preferences, mute/block checks, visibility rechecks, retries and expired-subscription cleanup remain in force. A provider-accepted push is not proof the OS displayed it. Browser/OS permissions, battery settings, connectivity and platform policies determine delivery.

## Verification

Run `node --test tests/push.test.cjs tests/pwa.test.cjs tests/remediation.test.cjs` in the frontend, and `pytest test_push_backend.py` in the backend with its dependencies installed. For a release, test two signed-in users on real devices: voice/video calls, answering before queue delivery, direct messages, posts, per-device disable, logout, and account switching. Live provider delivery requires configured VAPID keys and cannot be verified by the local unit tests.

Run `python -m unittest test_push_config -v` from `backend-python` for the offline configuration suite.
