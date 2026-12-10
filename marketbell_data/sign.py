"""Signs sessions.json with Ed25519, so the app takes only data this repo published.

    MB_SIGNING_KEY=<base64 key> python -m marketbell_data.sign site/sessions.json

writes site/sessions.json.sig: the base64 Ed25519 signature of the file's exact bytes.
The key is the 32-byte private seed, base64; it lives only in the `signing` environment's
secret on GitHub (and a backup in the owner's Keychain). The app holds the public halves
of the keys it trusts.

    python -m marketbell_data.sign --new-key

prints a new key pair, for setting up or replacing the key.
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def _private(key_b64: str) -> Ed25519PrivateKey:
    seed = base64.b64decode(key_b64.strip(), validate=True)
    if len(seed) != 32:
        raise ValueError("a signing key is 32 bytes")
    return Ed25519PrivateKey.from_private_bytes(seed)


def public_key(key_b64: str) -> str:
    raw = _private(key_b64).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def sign(data: bytes, key_b64: str) -> str:
    return base64.b64encode(_private(key_b64).sign(data)).decode()


def verify(data: bytes, signature_b64: str, public_b64: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_b64)).verify(
            base64.b64decode(signature_b64.strip()), data
        )
        return True
    except Exception:
        return False


def new_key() -> tuple[str, str]:
    seed = os.urandom(32)
    key = base64.b64encode(seed).decode()
    return key, public_key(key)


def main(argv: list[str]) -> int:
    if argv == ["--new-key"]:
        key, pub = new_key()
        print(f"private {key}\npublic  {pub}")
        return 0
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    key = os.environ.get("MB_SIGNING_KEY", "")
    if not key:
        print("MB_SIGNING_KEY is not set: refusing to publish unsigned data", file=sys.stderr)
        return 1
    path = Path(argv[0])
    data = path.read_bytes()
    signature = sign(data, key)
    assert verify(data, signature, public_key(key))
    path.with_name(path.name + ".sig").write_text(signature + "\n")
    print(f"signed {path} with key {public_key(key)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
