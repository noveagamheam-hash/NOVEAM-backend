"""VAPID settings with explicit secret-file support and sanitized diagnostics."""
import base64
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

NAMES = ('VAPID_PUBLIC_KEY', 'VAPID_PRIVATE_KEY', 'VAPID_SUBJECT')


class PushConfigurationError(ValueError):
    pass


def read_env_file(path):
    """Read only VAPID assignments; never execute shell commands or dotenv expansion."""
    try:
        text = Path(path).read_text(encoding='utf-8-sig')
    except (OSError, ValueError, UnicodeError):
        raise PushConfigurationError('secret_file_unreadable') from None
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, separator, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if not separator or key not in NAMES or key in values:
            raise PushConfigurationError('invalid_secret_file')
        if value.startswith(('"', "'")):
            if len(value) < 2 or value[-1] != value[0]:
                raise PushConfigurationError('invalid_secret_file')
            value = value[1:-1]
        values[key] = value
    return values


def config(environ=None):
    env = os.environ if environ is None else environ
    # Never combine an incomplete environment key pair with keys from a file.
    if any(name in env for name in NAMES):
        source = env
    elif env.get('VAPID_ENV_FILE', '').strip():
        source = read_env_file(env['VAPID_ENV_FILE'].strip())
    else:
        source = {}
    return tuple(source.get(name, '').strip() for name in NAMES)


def valid_subject(subject):
    if not subject or re.search(r'[\s\x00-\x1f\x7f]', subject) or 'REPLACE_' in subject:
        return False
    try:
        url = urlsplit(subject)
        if url.scheme == 'mailto':
            return bool(re.fullmatch(r'[^@/?#]+@[^@/?#]+\.[^@/?#]+', url.path)
                        and not url.query and not url.fragment)
        return bool(url.scheme == 'https' and url.hostname and not url.username
                    and not url.password and not url.fragment and url.port in (None, 443))
    except ValueError:
        return False


def decode(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]+={0,2}', value):
        raise ValueError()
    return base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)


def validate(values):
    public, private, subject = values
    if not any(values):
        raise PushConfigurationError('not_configured')
    if not all(values):
        raise PushConfigurationError('incomplete_configuration')
    if not valid_subject(subject):
        raise PushConfigurationError('invalid_subject')
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        public_bytes = decode(public)
        if len(public_bytes) != 65 or public_bytes[0] != 4:
            raise ValueError()
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_bytes)
        private_bytes = decode(private)
        key = (ec.derive_private_key(int.from_bytes(private_bytes, 'big'), ec.SECP256R1())
               if len(private_bytes) == 32 else serialization.load_der_private_key(private_bytes, password=None))
        if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
            raise ValueError()
        derived = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        if derived != public_bytes:
            raise PushConfigurationError('key_pair_mismatch')
    except PushConfigurationError:
        raise
    except ImportError:
        raise PushConfigurationError('missing_crypto_dependency') from None
    except Exception:
        raise PushConfigurationError('invalid_key_material') from None
    return values


def configuration_status():
    try:
        validate(config())
        return 'ready'
    except PushConfigurationError as error:
        return str(error)


def configured():
    return configuration_status() == 'ready'
