"""Explicit Firebase credentials; no implicit metadata discovery on Render."""
import json
import os
from pathlib import Path


class FirebaseConfigurationError(ValueError):
    """Messages contain only code-owned labels, never credential content."""


def service_account_info():
    raw = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if raw or path:
        try:
            info = json.loads(raw if raw else Path(path).read_text(encoding="utf-8"))
        except OSError:
            raise FirebaseConfigurationError("credential_file_unreadable") from None
        except (ValueError, UnicodeError):
            raise FirebaseConfigurationError("invalid_service_account_json") from None
        if not isinstance(info, dict):
            raise FirebaseConfigurationError("invalid_service_account_json")
    else:
        info = {
            "type": "service_account",
            "project_id": os.environ.get("FIREBASE_PROJECT_ID", "").strip(),
            "client_email": os.environ.get("FIREBASE_CLIENT_EMAIL", "").strip(),
            "private_key": os.environ.get("FIREBASE_PRIVATE_KEY", "").strip(),
        }
        if not any(info.get(k) for k in ("project_id", "client_email", "private_key")):
            return None
    if info.get("type") != "service_account":
        raise FirebaseConfigurationError("invalid_credential_type")
    for field in ("project_id", "client_email", "private_key"):
        if not isinstance(info.get(field), str) or not info[field].strip():
            raise FirebaseConfigurationError("missing_" + field)
        info[field] = info[field].strip()
    key = info["private_key"].replace("\\n", "\n").replace("\r\n", "\n").strip()
    if not (key.startswith("-----BEGIN PRIVATE KEY-----\n") and
            key.endswith("-----END PRIVATE KEY-----")):
        raise FirebaseConfigurationError("invalid_private_key_format")
    info["private_key"] = key + "\n"
    info.setdefault("token_uri", "https://oauth2.googleapis.com/token")
    return info


def initialize_firebase():
    """Validate credentials with the Admin SDK locally; reuse the default app."""
    import firebase_admin
    from firebase_admin import credentials

    try:
        return firebase_admin.get_app()
    except ValueError:
        pass
    info = service_account_info()
    if info is None:
        return None
    try:
        credential = credentials.Certificate(info)
    except (ValueError, TypeError):
        raise FirebaseConfigurationError("invalid_service_account_certificate") from None
    return firebase_admin.initialize_app(credential)
