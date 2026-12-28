"""Secret tokens for tablets, and later for logins."""

import hashlib
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    """We save only this. A fast hash is fine here, because nobody can guess 32 random bytes.

    A password is different: people choose weak ones, so it needs a slow hash.
    """
    return hashlib.sha256(token.encode()).digest()
