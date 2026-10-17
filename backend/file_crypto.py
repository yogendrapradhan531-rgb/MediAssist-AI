"""
file_crypto.py
--------------
Encrypts uploaded lab report files before they are stored in the database (encryption at rest),
using Fernet (AES-128-CBC + HMAC-SHA256) from the `cryptography` package.

The key comes from FILE_ENCRYPTION_KEY in backend/.env. If it isn't set, a key is generated once
and saved to backend/secrets/file_encryption.key. Back this key up: without it, stored files
can't be opened (the OCR text and everything else still works).
"""

import os

from cryptography.fernet import Fernet, InvalidToken

KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "secrets", "file_encryption.key")
_fernet: Fernet | None = None


def _load_key() -> bytes:
    env_key = os.getenv("FILE_ENCRYPTION_KEY", "").strip()
    if env_key:
        return env_key.encode()
    if os.path.exists(KEY_FILE):
        with open(KEY_FILE, "rb") as f:
            return f.read().strip()
    os.makedirs(os.path.dirname(KEY_FILE), exist_ok=True)
    key = Fernet.generate_key()
    with open(KEY_FILE, "wb") as f:
        f.write(key)
    print(f"[MediAssist] Created a new file-encryption key at {KEY_FILE} -- back it up.", flush=True)
    return key


def _get() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_load_key())
    return _fernet


def encrypt(data: bytes) -> bytes:
    return _get().encrypt(data)


def decrypt(token: bytes) -> bytes:
    try:
        return _get().decrypt(token)
    except InvalidToken:
        raise ValueError("This file can't be decrypted -- the file-encryption key has changed.")
