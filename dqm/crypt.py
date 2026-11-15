"""Encrypt stored source credentials. DQM_SECRET_KEY = one or more Fernet keys, comma separated.
The first encrypts; any can decrypt, so rotating = prepend a new key, restart, (later) drop the old one.
Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" """
import os
from cryptography.fernet import Fernet, InvalidToken, MultiFernet

PREFIX = "enc:"


def _f() -> MultiFernet:
    keys = os.environ.get("DQM_SECRET_KEY", "").strip()
    if not keys:
        raise RuntimeError("DQM_SECRET_KEY is not set (see dqm/crypt.py for how to generate one)")
    return MultiFernet([Fernet(k.strip()) for k in keys.split(",")])


def encrypt(s: str) -> str:
    return PREFIX + _f().encrypt(s.encode()).decode()


def decrypt(s: str) -> str:
    if not s.startswith(PREFIX):
        return s  # legacy plaintext row; encrypted at next startup
    try:
        return _f().decrypt(s[len(PREFIX):].encode()).decode()
    except InvalidToken:
        raise ValueError("stored credentials cannot be decrypted (wrong DQM_SECRET_KEY?)") from None


def sign(s: str) -> str:
    """Tamper-proof, URL-safe token carrying `s` (used in email links; no server-side storage)."""
    return _f().encrypt(s.encode()).decode()


def unsign(token: str, ttl: int | None = None) -> str | None:
    try:
        return _f().decrypt(token.encode(), ttl=ttl).decode()
    except (InvalidToken, UnicodeError):
        return None
