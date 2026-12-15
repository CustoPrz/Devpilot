import secrets
import string

ALPHABET = string.ascii_lowercase + string.digits


def new_slug(length: int = 7) -> str:
    """A random slug; 36^7 combinations is plenty for a personal shelf."""
    return "".join(secrets.choice(ALPHABET) for _ in range(length))
