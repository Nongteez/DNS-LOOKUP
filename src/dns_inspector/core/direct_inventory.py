"""Check and combine the rows of an application inventory. Nothing is looked up."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from urllib.parse import quote

from dns_inspector.core.errors import ValidationError
from dns_inspector.core.validators import domain_from_input, normalize_domain
from dns_inspector.models.direct_access import Application, Origin, Target

DEFAULT_PORTS = {"https": 443, "http": 80}
# Limits against accidents: an inventory is a list of known endpoints, not a range to search.
MAX_APPLICATIONS = 2_000
MAX_ORIGINS = 5_000
MAX_PATH = 2_000


@dataclass(frozen=True, slots=True)
class Field:
    key: str
    title: str
    width: int
    names: tuple[str, ...]  # headings that are recognised in an import file
    hint: str = ""


FIELDS: tuple[Field, ...] = (
    Field("name", "Application Name", 170, ("application", "app", "app name", "system", "service")),
    Field("domain", "Domain", 200, ("hostname", "host", "fqdn", "url", "website", "domain name",
                                    "domain / hostname")),
    Field("origins", "Origin IP", 210,
          ("origin", "origins", "origin ip address", "origin ip addresses", "origin address",
           "origin ips", "origin ip(s)", "origin addresses", "origin servers",
           "origin server", "server ip", "real ip", "backend", "backend ip"),
          "One or more, separated by commas: 192.0.2.10, 192.0.2.11:8443, http://192.0.2.12:8080"),
    Field("origin_host", "Origin Hostname", 150, ("origin host", "origin name", "origin fqdn"),
          "Used only when no origin IP is given"),
    Field("protocol", "Protocol", 74, ("scheme",), "https or http. Empty means https"),
    Field("port", "Port", 60, ("tcp port", "service port"), "Empty means 443 for https"),
    Field("path", "Path", 110, ("request path", "uri", "url path"), "Empty means /"),
    Field("environment", "Environment", 104, ("env", "stage")),
    Field("owner", "Owner", 120, ("application owner", "contact", "responsible")),
    Field("provider", "Expected Provider", 150, ("expected cloud waf provider", "waf",
          "waf provider", "cloud waf", "expected waf", "provider", "expected cdn"),
          "Empty means the expected provider of the profile, in Inspection Settings"),
    Field("cname", "Expected CNAME", 180, ("cname", "waf cname", "expected cname target")),
    Field("health", "Origin Health (external)", 150,
          ("health", "origin health", "origin status", "health status", "origin health status",
           "externally supplied origin health status"),
          "What another system reported. An inspection never fills this in"),
    Field("notes", "Notes", 180, ("note", "remark", "remarks", "comment", "comments")),
)  # fmt: skip
KEYS = tuple(f.key for f in FIELDS)
BY_KEY = {f.key: f for f in FIELDS}


@dataclass(frozen=True, slots=True)
class Problem:
    field: str
    text: str
    is_error: bool = True


@dataclass(frozen=True, slots=True)
class Check:
    """What is known about one row before anything is sent."""

    target: Target | None  # None when an error prevents testing
    problems: tuple[Problem, ...] = ()

    @property
    def errors(self) -> list[Problem]:
        return [p for p in self.problems if p.is_error]

    @property
    def missing_origin(self) -> bool:
        return self.target is not None and not self.target.origins

    def of(self, field: str) -> str:
        return "\n".join(p.text for p in self.problems if p.field == field)


_SEPARATORS = re.compile(r"[\s,;|]+")
_ORIGIN = re.compile(
    r"(?:(?P<protocol>[A-Za-z][A-Za-z0-9+.-]*)://)?"
    r"(?:\[(?P<six>[^\]]+)\]|(?P<host>[^:/\[\]]+)|(?P<bare>[0-9A-Fa-f:.]+))"
    r"(?::(?P<port>\d+))?/?"
)


def split_origins(text: str) -> list[str]:
    return [part for part in _SEPARATORS.split(text.strip()) if part]


def parse_protocol(text: str) -> str:
    value = text.strip().lower().removesuffix("://")
    if value not in ("", *DEFAULT_PORTS):
        raise ValidationError("Use https or http")
    return value or "https"


def parse_port(text: str, protocol: str) -> int:
    value = text.strip()
    if not value:
        return DEFAULT_PORTS[protocol]
    number = value.removesuffix(".0")  # Excel stores numbers this way
    if not number.isascii() or not number.isdigit() or not 1 <= int(number) <= 65_535:
        raise ValidationError("Use a port from 1 to 65535")
    return int(number)


def parse_path(text: str) -> str:
    value = text.strip() or "/"
    if not value.startswith("/"):
        raise ValidationError("Start the path with /")
    if len(value) > MAX_PATH:
        raise ValidationError(f"Use at most {MAX_PATH:,} characters")
    if "#" in value or "\\" in value:
        raise ValidationError("A path cannot contain # or \\")
    if any(not ch.isprintable() or ch.isspace() for ch in value):
        raise ValidationError("A path cannot contain spaces or control characters")
    return quote(value, safe="/%?=&:@!$'()*+,;~-._[]")


def parse_origin(text: str, protocol: str, port: int) -> Origin:
    """One endpoint, such as `192.0.2.10`, `[2001:db8::1]:8443` or `http://192.0.2.10:8080`."""
    if re.fullmatch(r"[0-9A-Fa-f:.]+/\d{1,3}", text):
        raise ValidationError(f"{text}: enter single addresses, not a network range")
    match = _ORIGIN.fullmatch(text)
    if ":" in text and not match:
        match = _ORIGIN.fullmatch(f"[{text}]")
    if not match:
        raise ValidationError(f"{text}: is not an IP address or host name")
    own = parse_protocol(match["protocol"]) if match["protocol"] else ""
    chosen = own or protocol
    if match["port"]:
        number = parse_port(match["port"], chosen)
    else:
        number = DEFAULT_PORTS[own] if own and own != protocol else port
    host = match["six"] or match["host"] or match["bare"]
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if match["six"] or match["bare"] or re.fullmatch(r"[\d.]+", host):
            raise ValidationError(f"{text}: is not a valid IP address") from None
        try:
            return Origin(normalize_domain(host), chosen, number)
        except ValidationError as exc:
            raise ValidationError(f"{text}: {str(exc)[0].lower()}{str(exc)[1:]}") from exc
    if "%" in host or address.is_unspecified or address.is_multicast or address.is_reserved:
        raise ValidationError(f"{text}: cannot be the address of a server")
    return Origin(str(address), chosen, number)


def check_application(app: Application, index: int = 0) -> Check:
    problems: list[Problem] = []

    def read[T](key: str, parse, fallback: T) -> T:
        try:
            return parse()
        except ValidationError as exc:
            problems.append(Problem(key, str(exc)))
            return fallback

    name = " ".join(app.name.split())
    if not name:
        problems.append(Problem("name", "Enter a name for the application"))
    if not app.domain.strip():
        problems.append(Problem("domain", "Enter the domain of the application"))
        domain = ""
    else:
        domain = read("domain", lambda: domain_from_input(app.domain), "")
    protocol = read("protocol", lambda: parse_protocol(app.protocol), "https")
    port = read("port", lambda: parse_port(app.port, protocol), DEFAULT_PORTS[protocol])
    path = read("path", lambda: parse_path(app.path), "/")
    origins: list[Origin] = []
    for part in split_origins(app.origins):
        origin = read("origins", lambda p=part: parse_origin(p, protocol, port), None)
        if origin is None:
            continue
        if origin in origins:
            problems.append(Problem("origins", f"{part}: is listed twice", is_error=False))
            continue
        origins.append(origin)
        if not origin.is_name and ipaddress.ip_address(origin.address).is_loopback:
            problems.append(Problem("origins", f"{part}: is this computer", is_error=False))
    host = ""
    if app.origin_host.strip():
        found = read(
            "origin_host", lambda: parse_origin(app.origin_host.strip(), protocol, port), None
        )
        if found:
            host = found.address
            if not app.origins.strip():
                origins.append(found)
            if host == domain:
                problems.append(
                    Problem("origin_host", "Is the public domain, not an origin", is_error=True)
                )
    if any(o.is_name and o.address == domain for o in origins) and host != domain:
        problems.append(Problem("origins", "The public domain is not an origin"))
    if app.cname.strip():
        read("cname", lambda: normalize_domain(app.cname.strip().replace("*", "x")), "")
    failed = any(p.is_error for p in problems)
    if not failed and not origins:
        problems.append(
            Problem("origins", "No origin: direct access will not be tested", is_error=False)
        )
    target = Target(
        index, name, domain, protocol, port, path, tuple(origins), host,
        app.environment.strip(), app.owner.strip(), app.provider.strip(),
        app.cname.strip().lower().removesuffix("."), app.health.strip(), app.notes.strip(),
    )  # fmt: skip
    return Check(None if failed else target, tuple(problems))


def check_inventory(applications: Sequence[Application]) -> list[Check]:
    """One check per row. A second row for the same web address is an error of that row."""
    checks: list[Check] = []
    seen: dict[tuple, int] = {}
    origins = 0
    for number, app in enumerate(applications):
        check = check_application(app, number)
        extra: list[Problem] = []
        if target := check.target:
            key = (target.domain, target.protocol, target.port, target.path)
            first = seen.setdefault(key, number)
            origins += len(target.origins)
            if first != number:
                extra.append(
                    Problem("domain", f"Row {first + 1} has the same web address. Combine them")
                )
            elif number >= MAX_APPLICATIONS:
                extra.append(Problem("name", f"Use at most {MAX_APPLICATIONS:,} applications"))
            elif origins > MAX_ORIGINS:
                extra.append(Problem("origins", f"Use at most {MAX_ORIGINS:,} origins"))
        if extra:
            check = Check(None, (*check.problems, *extra))
        checks.append(check)
    return checks


# -- import -----------------------------------------------------------------------------------


def _heading(text: str) -> str:
    return re.sub(r"[\s_*\-]+", " ", text).strip().casefold()


_HEADINGS = {_heading(name): f.key for f in FIELDS for name in (f.title, f.key, *f.names)}


def field_of(heading: str) -> str:
    """The field a column heading names, or nothing. `Origin IP 2` is another origin."""
    text = _heading(heading)
    return _HEADINGS.get(text) or _HEADINGS.get(re.sub(r"\s*\(?\d+\)?$", "", text), "")


def guess_columns(rows: Sequence[Sequence[str]]) -> tuple[list[str], bool]:
    """A field for every column, and whether the first row holds headings."""
    if not rows:
        return [], False
    count = max(len(r) for r in rows)
    found = [field_of(cell) for cell in rows[0]] + [""] * (count - len(rows[0]))
    if sum(bool(f) for f in found) >= 2 or (count == 1 and found[0]):
        used: set[str] = set()
        for number, key in enumerate(found):
            if key in used and key != "origins":  # only origins may have several columns
                found[number] = ""
            used.add(key)
        return found, True
    return [KEYS[i] if i < 3 else "" for i in range(count)], False


def applications_from(rows: Sequence[Sequence[str]], columns: Sequence[str]) -> list[Application]:
    """Rows of a file as applications. Rows with the same name and domain are combined, and a
    row that names only an origin belongs to the application above it."""
    found: list[Application] = []
    known: dict[tuple[str, str], Application] = {}
    for row in rows:
        values: dict[str, str] = {}
        for key, cell in zip(columns, row, strict=False):
            text = cell.strip()
            if key and text:
                values[key] = f"{values[key]}, {text}" if key in values else text
        if not values:
            continue
        name, domain = values.get("name", ""), values.get("domain", "")
        if not name and not domain and found and values.get("origins"):
            app = found[-1]
        else:
            app = known.get((name.casefold(), domain.casefold()))
        if app is None:
            app = Application(**values)
            known[name.casefold(), domain.casefold()] = app
            found.append(app)
        else:
            _combine(app, values)
    return found


def _combine(app: Application, values: dict[str, str]) -> None:
    before = split_origins(app.origins)
    added = [_own_endpoint(app, part, values) for part in split_origins(values.get("origins", ""))]
    app.origins = ", ".join(dict.fromkeys([*before, *added]))
    if (health := values.get("health")) and health != app.health:
        if app.health and len(before) == 1 and before[0] not in app.health:
            app.health = f"{before[0]}: {app.health}"
        note = f"{', '.join(added)}: {health}" if added else health
        app.health = f"{app.health}; {note}" if app.health else note
    for key in KEYS:
        if key not in ("origins", "health", "protocol", "port") and not getattr(app, key):
            setattr(app, key, values.get(key, ""))


def _own_endpoint(app: Application, part: str, values: dict[str, str]) -> str:
    """Keep a protocol or port that a row states for its own origin only."""
    protocol, port = values.get("protocol", ""), values.get("port", "").removesuffix(".0")
    same = (protocol.lower() or app.protocol.lower(), port or app.port.removesuffix(".0")) == (
        app.protocol.lower(), app.port.removesuffix(".0"),
    )  # fmt: skip
    if same or "://" in part or not re.fullmatch(r"[0-9A-Fa-f.:]+|[\w.-]+", part):
        return part
    six = ":" in part
    if six and not _is_ip(part):
        return part
    host = f"[{part}]" if six else part
    scheme = f"{protocol.lower()}://" if protocol else ""
    return f"{scheme}{host}{f':{port}' if port else ''}"


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


TEMPLATE_ROWS = (
    ("Customer Portal", "portal.example.com", "192.0.2.10, 192.0.2.11", "", "https", "443", "/",
     "Production", "Web team", "Radware Cloud WAF", "", "", ""),
    ("Order API", "api.example.com", "198.51.100.20:8443", "", "https", "443", "/health",
     "Production", "Integration team", "Radware Cloud WAF", "", "", ""),
)  # fmt: skip


def with_values(app: Application, values: dict[str, str]) -> Application:
    return replace(app, **values)
