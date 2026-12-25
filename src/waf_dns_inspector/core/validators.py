"""Validation and normalisation of everything a user can type or import."""

from __future__ import annotations

import ipaddress
import re
import unicodedata

from waf_dns_inspector.core.errors import ValidationError
from waf_dns_inspector.models.inspection import DomainEntry

MAX_PROFILE_NAME = 80
_LABEL = re.compile(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?")
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}  # fmt: skip


def normalize_domain(raw: str) -> str:
    """Return the lowercase ASCII form of a domain, or raise ValidationError.

    The result only holds letters, digits, '-', '_' and '.', and never starts
    with '-', so it cannot be read as an nslookup option.
    """
    text = raw.strip()
    if not text:
        raise ValidationError("Empty value")
    if "://" in text or "/" in text:
        raise ValidationError("Looks like a URL; enter only the host name")
    if any(ch.isspace() for ch in text):
        raise ValidationError("Contains spaces; use one domain per line")
    if is_ip(text):
        raise ValidationError("Is an IP address, not a domain")
    if ":" in text:
        raise ValidationError("Contains a port or colon; enter only the host name")
    text = text.removesuffix(".").lower()
    if not text.isascii():
        try:
            text = text.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValidationError("Contains characters that are not valid in a domain") from exc
    labels = text.split(".")
    if len(text) > 253:
        raise ValidationError("Is longer than 253 characters")
    if len(labels) < 2:
        raise ValidationError("Is not fully qualified (for example host.example.com)")
    for label in labels:
        if not label:
            raise ValidationError("Has an empty part between dots")
        if len(label) > 63:
            raise ValidationError("Has a part longer than 63 characters")
        if not _LABEL.fullmatch(label):
            raise ValidationError(f"Has an invalid part: {label!r}")
    return text


def analyze_domains(text: str) -> list[DomainEntry]:
    """Classify every non-empty line. Nothing is dropped."""
    entries: list[DomainEntry] = []
    seen: set[str] = set()
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            domain = normalize_domain(line)
        except ValidationError as exc:
            entries.append(DomainEntry(number, line, None, str(exc)))
            continue
        entries.append(DomainEntry(number, line, domain, is_duplicate=domain in seen))
        seen.add(domain)
    return entries


def is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def validate_dns_server(text: str) -> str:
    value = text.strip()
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise ValidationError("Enter a valid IPv4 or IPv6 address") from exc
    if "%" in value:
        raise ValidationError("IPv6 zone identifiers are not supported")
    if address.is_unspecified or address.is_multicast:
        raise ValidationError("This address cannot be a DNS server")
    return str(address)


def validate_profile_name(text: str) -> str:
    name = " ".join(text.split())
    if not name:
        raise ValidationError("Enter a profile name")
    if len(name) > MAX_PROFILE_NAME:
        raise ValidationError(f"Use {MAX_PROFILE_NAME} characters or fewer")
    if any(unicodedata.category(ch) == "Cc" for ch in name):
        raise ValidationError("The name contains control characters")
    return name


def sanitize_filename(text: str, fallback: str = "Profile") -> str:
    """Turn any text into one safe path component on Windows and macOS."""
    cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in text)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_-")[:60].rstrip("_-")
    if not cleaned:
        return fallback
    return f"{cleaned}_" if cleaned.upper() in _WINDOWS_RESERVED else cleaned
