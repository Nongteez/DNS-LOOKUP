"""Remove secrets from HTTP evidence before it is stored, shown or exported."""

from __future__ import annotations

import re
from collections.abc import Iterable

HIDDEN = "[redacted]"
_HEADERS = {
    "authorization", "proxy-authorization", "authentication-info", "cookie", "set-cookie",
    "set-cookie2", "x-api-key", "x-auth-token", "x-csrf-token", "x-xsrf-token",
    "x-amz-security-token",
}  # fmt: skip
_NAME = (
    r"[\w.\-]*(?:token|secret|passw(?:or)?d|passwd|pwd|api[_-]?key|access[_-]?key|signature|"
    r"credential|session|jwt|auth|csrf|xsrf|otp|sso|samlrequest|samlresponse)[\w.\-]*"
    r"|sig|sid|pin|code|state|nonce|key"
)
_SECRET_NAME = re.compile(_NAME, re.IGNORECASE)
_PARAMETER = re.compile(rf"([?&;#](?:{_NAME})=)[^&;#\s\"'<>]+", re.IGNORECASE)
_USERINFO = re.compile(r"(\b[a-z][a-z0-9+.\-]*://)[^/?#\s@]+@", re.IGNORECASE)
_LINE = re.compile(
    rf"(?im)^((?:[<>]\s*)?(?:{'|'.join(map(re.escape, sorted(_HEADERS)))})\s*:[ \t]*+)"
    r"(?!\[redacted).+$"
)
_BEARER = re.compile(r"\b(bearer|basic)\s+[A-Za-z0-9+/=._~\-]{8,}", re.IGNORECASE)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]*")


def redact_text(text: str) -> str:
    """Addresses, header lines and tokens inside any text."""
    text = _USERINFO.sub(rf"\1{HIDDEN}@", text)
    text = _PARAMETER.sub(rf"\1{HIDDEN}", text)
    text = _LINE.sub(rf"\1{HIDDEN}", text)
    return _JWT.sub(HIDDEN, _BEARER.sub(rf"\1 {HIDDEN}", text))


def redact_header(name: str, value: str) -> str:
    """The name of a cookie says something about the server; its value belongs to a session."""
    lower = name.strip().lower()
    if lower == "set-cookie":
        cookie = value.partition("=")[0].strip()
        return f"{cookie}={HIDDEN}" if cookie and "=" in value else HIDDEN
    if lower in ("www-authenticate", "proxy-authenticate"):
        return redact_text(value)  # names the method, not a secret
    if lower in _HEADERS or _SECRET_NAME.fullmatch(lower):
        return HIDDEN
    return redact_text(value)


def redact_headers(headers: Iterable[tuple[str, str]]) -> list[list[str]]:
    return [[name, redact_header(name, value)] for name, value in headers]
