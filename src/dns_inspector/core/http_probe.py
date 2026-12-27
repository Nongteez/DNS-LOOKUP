"""One read-only HTTP request with the system's curl, and what its output says.

The address of the application is never changed: for an origin, curl is only told where to
connect. Host, SNI and the name in the certificate are therefore those of the application.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from html import unescape

from dns_inspector import __version__
from dns_inspector.core.clock import utc_now
from dns_inspector.core.redaction import redact_headers, redact_text
from dns_inspector.models.direct_access import Exchange, Origin, Target, TechnicalResult, TlsState
from dns_inspector.platform.curl import CurlOutput, CurlRunner, HttpRunner, find_curl

MAX_BODY = 1_000_000
_MAX_OUTPUT = MAX_BODY + 400_000  # curl accepts up to 300 KB of headers
_MAX_LOG = 40_000
_MARK = "@@DNS-INSPECTOR@@"
_MIN_VERSION = (7, 70)
_GRACE_S = 5

_TOO_LARGE, _TIMED_OUT, _NO_CONNECTION = 63, 28, 7
_NO_HOST = 6
_TLS_CODES = {35, 51, 53, 54, 58, 59, 60, 64, 66, 77, 80, 82, 83, 90, 91, 98}
_TITLE = re.compile(rb"<title[^>]*>(.*?)</title", re.IGNORECASE | re.DOTALL)
_CHARSET = re.compile(rb"charset\s*=\s*[\"']?\s*([\w\-]+)", re.IGNORECASE)
_CERTIFICATE = re.compile(
    r"-----BEGIN CERTIFICATE-----.*?(?:-----END CERTIFICATE-----|\Z)", re.DOTALL
)
_KEY_DATA = re.compile(r"(?m)^(\*\s+(?:rsa\([ne]\)|Signature|ec[\w ()]*|pub[\w ()]*):) .{60,}$")
_MEASURES = (
    "http_code", "http_version", "method", "remote_ip", "remote_port", "local_ip", "local_port",
    "ssl_verify_result", "num_redirects", "redirect_url", "content_type", "size_header",
    "size_download", "time_namelookup", "time_connect", "time_appconnect", "time_starttransfer",
    "time_total", "errormsg", "curl_version",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Engine:
    path: str = ""
    version: str = ""
    problem: str = ""

    @property
    def label(self) -> str:
        return self.version or self.problem


class HttpProbe:
    def __init__(self, runner: HttpRunner | None = None, executable: str | None = None) -> None:
        self._runner = runner or CurlRunner()
        self._executable = executable or find_curl() or ""

    def engine(self) -> Engine:
        """Which curl will be used, or why none can."""
        if not self._executable:
            return Engine(problem="The curl command of the operating system was not found.")
        found = self._runner.run([self._executable, "-q", "-V"], 10, threading.Event(), 20_000)
        text = found.stdout.decode("utf-8", "replace")
        match = re.match(r"curl (\d+)\.(\d+)\S*", text)
        if not match:
            return Engine(self._executable, problem="curl does not start on this computer.")
        name = " ".join(text.splitlines()[0].split()[:4])
        if (int(match[1]), int(match[2])) < _MIN_VERSION:
            return Engine(self._executable, name, "curl 7.70 or later is needed.")
        return Engine(self._executable, name)

    def command(self, target: Target, origin: Origin | None, timeout_s: int) -> list[str]:
        limit = str(max(1, timeout_s))
        command = [
            self._executable or "curl",
            "-q",  # ignore the user's own curl settings; this has to come first
            "--globoff",
            "--verbose",
            "--silent",
            "--show-error",
            "--include",
            "--http1.1",  # the only version with a status text
            "--proto", "=http,https",
            "--noproxy", "*",
            "--ssl-revoke-best-effort",
            "--connect-timeout", limit,
            "--max-time", limit,
            "--max-filesize", str(MAX_BODY),
            "--user-agent", f"DNS-Inspector/{__version__}",
            "--write-out", f"%{{stderr}}\n{_MARK}%{{json}}",
        ]  # fmt: skip
        if origin:
            place = f"{target.domain}:{origin.port}"
            if origin.is_name:
                command += ["--connect-to", f"{place}:{origin.address}:{origin.port}"]
            else:
                address = f"[{origin.address}]" if ":" in origin.address else origin.address
                command += ["--resolve", f"{place}:{address}"]
        return [*command, "--url", target.url(origin)]

    def request(
        self,
        target: Target,
        origin: Origin | None,
        timeout_s: int,
        cancel: threading.Event,
        acquire: Callable[[], bool] = lambda: True,
    ) -> tuple[Exchange, str]:
        """One attempt: the evidence and its log. `acquire` waits for the turn of this request."""
        url = redact_text(target.url(origin))
        exchange = Exchange(url=url, endpoint=origin.label if origin else "", attempts=1)
        if not acquire():
            exchange.result, exchange.timestamp = TechnicalResult.CANCELLED, utc_now()
            exchange.error = "Cancelled before the request was sent"
            return exchange, f"{exchange.error}\n"
        command = self.command(target, origin, timeout_s)
        exchange.timestamp = utc_now()
        output = self._runner.run(command, timeout_s + _GRACE_S, cancel, _MAX_OUTPUT)
        diagnostics, _, measured = output.stderr.partition(_MARK)
        try:
            data = json.loads(measured) if measured.strip() else {}
        except json.JSONDecodeError:
            data = {}
        head, body = _split(output.stdout, data)
        _read_connection(exchange, data, diagnostics)
        _read_response(exchange, head, body, data, output)
        _judge(exchange, target, origin, data, diagnostics, output)
        return exchange, _log_text(command, exchange, output, diagnostics, head, body, data)


# -- reading the output ------------------------------------------------------------------------


def _split(raw: bytes, data: dict) -> tuple[str, bytes]:
    """Headers and body. curl counts the header bytes, also of interim answers."""
    size = data.get("size_header")
    if not isinstance(size, int) or size <= 0 or size > len(raw):
        found = re.match(rb"(?:HTTP/[^\r\n]*\r?\n(?:[^\r\n]+\r?\n)*\r?\n)+", raw)
        size = found.end() if found else 0
    return raw[:size].decode("latin-1").replace("\r\n", "\n"), raw[size:]


def _read_connection(exchange: Exchange, data: dict, diagnostics: str) -> None:
    exchange.connected_ip = str(data.get("remote_ip") or "")
    exchange.connected_port = max(0, int(data.get("remote_port") or 0))
    exchange.local_ip = str(data.get("local_ip") or "")
    exchange.connect_ms = _milliseconds(data, "time_connect")
    exchange.duration_ms = _milliseconds(data, "time_total")
    exchange.connected = bool(exchange.connected_ip) and exchange.connect_ms > 0


def _milliseconds(data: dict, name: str) -> int:
    seconds = float(data.get(name) or 0)
    return max(1, round(seconds * 1000)) if seconds > 0 else 0


def _read_response(
    exchange: Exchange, head: str, body: bytes, data: dict, output: CurlOutput
) -> None:
    blocks = [b for b in re.split(r"\n\n", head) if b.startswith("HTTP/")]
    if not blocks:
        return
    first, *rest = blocks[-1].splitlines()  # earlier ones are 1xx answers
    match = re.match(r"HTTP/(\S+)\s+(\d{3})\s*(.*)", first)
    if not match or match[2].startswith("1"):
        return
    exchange.http_version, exchange.status = match[1], int(match[2])
    exchange.reason = match[3].strip()[:200]
    pairs = [
        (name.strip()[:200], value.strip()[:2_000])
        for name, colon, value in (line.partition(":") for line in rest)
        if colon and not name.startswith((" ", "\t"))
    ][:100]
    exchange.headers = redact_headers(pairs)
    values = {name.lower(): value for name, value in pairs}
    exchange.content_type = values.get("content-type", "")
    length = values.get("content-length", "")
    exchange.content_length = int(length) if length.isdecimal() and len(length) < 16 else None
    location = str(data.get("redirect_url") or "") or values.get("location", "")
    exchange.location = redact_text(location) if 300 <= exchange.status < 400 else ""
    exchange.body_bytes = len(body)
    exchange.title = page_title(body, exchange.content_type)
    if output.exit_code == 0 and body:
        exchange.body_digest = hashlib.sha256(body).hexdigest()


def page_title(body: bytes, content_type: str) -> str:
    match = _TITLE.search(body)
    if not match:
        return ""
    charset = _CHARSET.search(content_type.encode("latin-1", "replace")) or _CHARSET.search(
        body[:4096]
    )
    try:
        text = match[1].decode(charset[1].decode("ascii") if charset else "utf-8", "replace")
    except (LookupError, UnicodeError):
        text = match[1].decode("utf-8", "replace")
    text = " ".join(unescape(text).split())
    return redact_text("".join(ch for ch in text if ch.isprintable()))[:200]


def same_address(first: str, second: str) -> bool:
    try:
        return ipaddress.ip_address(first) == ipaddress.ip_address(second)
    except ValueError:
        return first == second


def _judge(
    exchange: Exchange,
    target: Target,
    origin: Origin | None,
    data: dict,
    diagnostics: str,
    output: CurlOutput,
) -> None:
    code = output.exit_code
    exchange.exit_code = code
    # Only the curl line: the details of a TLS problem are many lines of advice.
    exchange.error = redact_text(str(data.get("errormsg") or "")) if code else ""
    if (origin.protocol if origin else target.protocol) == "http":
        exchange.tls = TlsState.UNUSED
    elif float(data.get("time_appconnect") or 0) > 0:
        exchange.tls = TlsState.VERIFIED  # curl goes on only after a successful check
    if output.start_error:
        exchange.result = TechnicalResult.NETWORK_ERROR
        exchange.error = f"curl could not be started: {output.start_error}"
    elif output.cancelled:
        exchange.result, exchange.error = TechnicalResult.CANCELLED, "Cancelled during the request"
    elif exchange.has_response:
        exchange.result = TechnicalResult.HTTP_RESPONSE
        if code == _TOO_LARGE or output.truncated:
            exchange.notes.append(f"Only the first {MAX_BODY // 1_000_000} MB of the page was read")
        elif code:
            exchange.notes.append("The connection ended before the page was complete")
        if origin and not origin.is_name and not same_address(
            exchange.connected_ip, origin.address
        ):  # fmt: skip
            exchange.result = TechnicalResult.UNEXPECTED_ENDPOINT
            exchange.notes.append("Connected to an address other than the configured origin")
    else:
        exchange.result = _failure(exchange, code, diagnostics, output)
        if exchange.result is TechnicalResult.TLS_FAILED:
            exchange.tls = TlsState.FAILED


def _failure(
    exchange: Exchange, code: int | None, diagnostics: str, output: CurlOutput
) -> TechnicalResult:
    text = f"{exchange.error}\n{diagnostics}".lower()
    if output.timed_out or code == _TIMED_OUT:
        exchange.error = exchange.error or "No answer within the time limit"
        return TechnicalResult.TIMEOUT
    if code == _NO_HOST:
        return TechnicalResult.DNS_FAILED
    if code == _NO_CONNECTION:
        if "refused" in text:
            return TechnicalResult.REFUSED
        return TechnicalResult.TIMEOUT if "timed out" in text else TechnicalResult.NETWORK_ERROR
    if code in _TLS_CODES and not re.search(r"connection (?:was )?reset|recv failure", text):
        exchange.connected = True
        return TechnicalResult.TLS_FAILED
    exchange.error = exchange.error or f"curl ended with code {code}"
    return TechnicalResult.NETWORK_ERROR


# -- log ------------------------------------------------------------------------------------------


def _log_text(
    command: list[str],
    exchange: Exchange,
    output: CurlOutput,
    diagnostics: str,
    head: str,
    body: bytes,
    data: dict,
) -> str:
    """What curl was asked and what it wrote. Secrets, keys and the page itself are left out."""
    shown = subprocess.list2cmdline(["curl", *command[1:]]).replace("\n", "\\n")
    notes = _KEY_DATA.sub(r"\1 [omitted]", _CERTIFICATE.sub("[certificate omitted]", diagnostics))
    code = "none" if output.exit_code is None else output.exit_code
    if output.cancelled or output.timed_out:
        code = f"{code} (stopped by DNS Inspector)"
    headers = "\n".join(
        [head.split("\n\n")[-2].split("\n")[0] if "\n\n" in head else ""]
        + [f"{name}: {value}" for name, value in exchange.headers]
    ).strip()
    measured = "\n".join(
        f"{name}: {data[name]}" for name in _MEASURES if data.get(name) not in (None, "")
    )
    size = f"{len(body):,} bytes" if body else "empty"
    parts = [
        ("Command", shown),
        ("Started", exchange.timestamp),
        ("Exit code", str(code)),
        ("Start error", output.start_error),
        ("Standard error", notes.strip()),
        ("Standard output, headers", headers),
        (
            "Standard output, body",
            f"[{size}, not stored]" + (f" SHA-256 {exchange.body_digest}" if body else "")
            if exchange.has_response
            else "",
        ),
        ("Measurements", measured),
    ]
    text = "\n\n".join(f"[{name}]\n{value}" for name, value in parts if value)
    text = redact_text(text)
    if len(text) > _MAX_LOG:
        text = f"{text[:_MAX_LOG]}\n[The log was cut at {_MAX_LOG:,} characters]"
    return text + "\n"
