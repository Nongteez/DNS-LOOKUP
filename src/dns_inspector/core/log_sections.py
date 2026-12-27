"""Read a stored diagnostic log back into its parts. Nothing is added that it does not say.

The logs are written by `core.http_probe` and `services.direct_inspector`. A part that is not
there stays absent, and the caller says so. Secrets are removed when a log is written and once
more here, so that a log of an earlier version is not shown with less protection.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from dns_inspector.core.redaction import redact_text

COMMAND, STARTED, EXIT_CODE = "Command", "Started", "Exit code"
START_ERROR, STDERR = "Start error", "Standard error"
STDOUT_HEAD, STDOUT_BODY = "Standard output, headers", "Standard output, body"
MEASURES = "Measurements"
RESOLVER, EARLIER, DNS_OUTPUT = "Resolver", "Earlier attempts", "Command and output"
DURATION, MESSAGE, HOSTS = "Duration", "Message", "Hosts file of this computer"
_HTTP = (COMMAND, STARTED, EXIT_CODE, START_ERROR, STDERR, STDOUT_HEAD, STDOUT_BODY, MEASURES)
_DNS = (RESOLVER, STARTED, EARLIER, DNS_OUTPUT, EXIT_CODE, DURATION, MESSAGE, HOSTS)

_ATTEMPT = re.compile(r"(?m)^=== Attempt (\d+) ===\n")
_CUT = re.compile(r"(?m)^\[The log was cut at .*\]$")
_CERTIFICATE = re.compile(
    r"(?im)^\*\s+(subject|issuer|start date|expire date|subjectAltName|SSL certificate verify "
    r"\w+)\s*:?\s*(.*)$"
)
_TLS = re.compile(r"(?i)\b(?:ssl|tls|tlsv1|alpn|certificate|schannel|cipher)\b")
_TIMES = (
    ("time_namelookup", "Name resolved"),
    ("time_connect", "Connected"),
    ("time_appconnect", "TLS ready"),
    ("time_starttransfer", "First byte"),
    ("time_total", "Total"),
)


@dataclass(frozen=True, slots=True)
class LogPart:
    """One attempt of a request, or one lookup."""

    number: int
    sections: dict[str, str] = field(default_factory=dict)
    is_cut: bool = False

    def get(self, name: str) -> str:
        return self.sections.get(name, "")

    @property
    def request(self) -> list[str]:
        """Request line and headers as curl sent them: the last block of `>` lines."""
        blocks: list[list[str]] = [[]]
        for line in self.get(STDERR).splitlines():
            if line.startswith("> ") and line[2:].strip():
                blocks[-1].append(line[2:].rstrip())
            elif blocks[-1]:
                blocks.append([])
        return next((b for b in reversed(blocks) if b), [])

    @property
    def tls(self) -> list[str]:
        """What curl wrote about the TLS connection."""
        lines = self.get(STDERR).splitlines()
        return [x[1:].strip() for x in lines if x.startswith("*") and _TLS.search(x)]

    @property
    def certificate(self) -> list[str]:
        """Subject, issuer and dates, when this build of curl reports them."""
        found = _CERTIFICATE.findall(self.get(STDERR))
        return [f"{name[0].upper()}{name[1:]}: {value.strip()}" for name, value in found]

    @property
    def measures(self) -> dict[str, str]:
        pairs = (line.partition(": ") for line in self.get(MEASURES).splitlines())
        return {name: value for name, colon, value in pairs if colon}

    @property
    def timing(self) -> list[str]:
        """Milliseconds from the start of the request. Steps that did not happen are left out."""
        found = []
        for name, title in _TIMES:
            try:
                seconds = float(self.measures.get(name, ""))
            except ValueError:
                continue
            if seconds > 0:
                found.append(f"{title}: {seconds * 1000:,.0f} ms")
        return found

    @property
    def output(self) -> str:
        """What the program itself wrote, without the notes of this application."""
        names = (EARLIER, DNS_OUTPUT, STDERR, STDOUT_HEAD, STDOUT_BODY)
        found = [(n, self.get(n)) for n in names if self.get(n)]
        if len(found) == 1:
            return found[0][1]
        return "\n\n".join(f"[{name}]\n{text}" for name, text in found)


def read_log(text: str) -> list[LogPart]:
    """The attempts in their order. Empty when there is no log."""
    text = redact_text(text)
    if not text.strip():
        return []
    pieces = _ATTEMPT.split(text)
    if len(pieces) == 1:
        return [_part(1, text)]
    return [_part(int(n), body) for n, body in zip(pieces[1::2], pieces[2::2], strict=True)]


def _part(number: int, text: str) -> LogPart:
    """Only known titles count, and only in their order: a server could send a similar line."""
    is_cut = bool(_CUT.search(text))
    titles: Sequence[str] = _DNS if text.lstrip().startswith(f"[{RESOLVER}]") else _HTTP
    sections: dict[str, list[str]] = {}
    place, current = -1, ""
    for line in _CUT.sub("", text).splitlines():
        title = line[1:-1] if line.startswith("[") and line.endswith("]") else ""
        if title in titles and titles.index(title) > place:
            place, current = titles.index(title), title
            sections[title] = []
        elif current:
            sections[current].append(line)
    return LogPart(number, {k: "\n".join(v).strip("\n") for k, v in sections.items()}, is_cut)


def dns_command(part: LogPart) -> str:
    """The command line of a lookup, which is the first line of its output."""
    first = part.get(DNS_OUTPUT).partition("\n")[0]
    return first.removeprefix("> ").strip() if first else ""
