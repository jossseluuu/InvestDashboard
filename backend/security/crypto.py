"""Field-level and file encryption with Fernet.

In development, if ENCRYPTION_KEY is missing, a key is generated once and stored in
DATA_DIR/.dev_encryption_key so data survives restarts. Production requires ENCRYPTION_KEY.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from config import Config


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    key = Config.ENCRYPTION_KEY
    if not key:
        if not (Config.DEV_MODE or Config.TESTING):
            raise RuntimeError("ENCRYPTION_KEY is not configured")
        Config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        path = Config.DATA_DIR / ".dev_encryption_key"
        if path.exists():
            key = path.read_text().strip()
        else:
            key = Fernet.generate_key().decode()
            path.write_text(key)
    return Fernet(key.encode() if isinstance(key, str) else key)


def reset_key_cache() -> None:
    _fernet.cache_clear()


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Cannot decrypt value: wrong ENCRYPTION_KEY or corrupted data") from exc


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(data: bytes) -> bytes:
    return _fernet().decrypt(data)
