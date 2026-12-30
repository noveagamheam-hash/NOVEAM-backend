"""Create a private VAPID file once, or check settings without printing secrets."""
import argparse
import base64
import os
from pathlib import Path

from push_config import config, read_env_file, validate, valid_subject, NAMES, PushConfigurationError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--subject', help='Contact URL (https://...) or mailto: address')
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('.env.push'))
    parser.add_argument('--check', action='store_true', help='Validate configuration without displaying any values')
    parser.add_argument('--env-file', type=Path, help='File to validate with --check; otherwise check environment settings')
    args = parser.parse_args(argv)
    try:
        if args.check:
            source = read_env_file(args.env_file) if args.env_file else None
            values = tuple(source.get(name, '') for name in NAMES) if source is not None else config()
            validate(values)
            print('VAPID configuration is valid; public and private keys match. No push was sent.')
            return 0
        if args.env_file:
            parser.error('--env-file requires --check')
        if not args.subject or not valid_subject(args.subject):
            parser.error('Provide --subject with a valid contact HTTPS URL or mailto: address')
        if args.output.exists():
            raise PushConfigurationError('output_exists_keep_existing_keys')
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization
        key = ec.generate_private_key(ec.SECP256R1())
        private = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        encode = lambda value: base64.urlsafe_b64encode(value).decode().rstrip('=')
        values = (encode(public), encode(private), args.subject)
        validate(values)
        descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as output:
            output.write(''.join(name + '=' + value + '\n' for name, value in zip(NAMES, values)))
        print('Created private VAPID file. Keep it out of source control and preserve the key pair across deployments.')
        return 0
    except (PushConfigurationError, OSError, ImportError) as error:
        label = str(error) if isinstance(error, PushConfigurationError) else 'dependency_or_file_error'
        print('VAPID setup failed: ' + label)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
