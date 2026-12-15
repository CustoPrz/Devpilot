"""Paths whose content must never reach a model, an event, a log or the API."""

from fnmatch import fnmatch
from pathlib import PurePosixPath

DEFAULT_RULES: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "id_rsa*",
    "*.sqlite",
    "secrets.*",
    "credentials*.json",
)


def matching_rule(path: str, rules: tuple[str, ...] = DEFAULT_RULES) -> str | None:
    """Return the first rule matching the file name, or None. Matching is on the basename."""
    name = PurePosixPath(path).name
    return next((rule for rule in rules if fnmatch(name, rule)), None)
