"""Stands in for curl. No test asks a server on the internet; some use one on this computer."""

from __future__ import annotations

import json
import threading
from collections import Counter
from dataclasses import dataclass, field

from dns_inspector.core.http_probe import _MARK, HttpProbe
from dns_inspector.platform.curl import CurlOutput

PAGE = "<html><head><title>{}</title></head><body>{}</body></html>"


@dataclass
class Reply:
    """What a server answers, or the curl code of a failure."""

    status: int = 200
    reason: str = "OK"
    title: str = "Example"
    body: str = ""
    headers: dict = field(default_factory=dict)
    code: int = 0
    error: str = ""
    diagnostics: str = ""
    connected: bool = True
    ip: str = ""  # another address than the requested one
    ms: int = 42


TIMEOUT = Reply(code=28, error="Connection timed out after 5002 milliseconds", connected=False)
REFUSED = Reply(
    code=7,
    error="Failed to connect: Could not connect to server",
    diagnostics="* connect to 192.0.2.10 port 443 failed: Connection refused",
    connected=False,
)
BAD_CERTIFICATE = Reply(
    code=60,
    error="schannel: SEC_E_UNTRUSTED_ROOT (0x80090325) - The certificate chain was issued by an "
    "authority that is not trusted.",
)
RESET = Reply(code=35, error="Recv failure: Connection was reset")


def value_of(argv, name):
    return argv[argv.index(name) + 1] if name in argv else ""


class FakeCurl:
    """Replies by (domain, endpoint). The endpoint of normal access is empty."""

    def __init__(self, replies=None, public="203.0.113.10") -> None:
        self.replies = replies or {}
        self.public = public
        self.calls: list[list[str]] = []
        self.gate: threading.Event | None = None
        self.version = "curl 8.9.1 (Windows) libcurl/8.9.1 Schannel\n"
        self.running = 0
        self.most = 0  # requests at the same time
        self._lock = threading.Lock()

    def run(self, argv, timeout_s, cancel, max_bytes):
        argv = list(argv)
        if argv[-1] == "-V":
            return CurlOutput(self.version.encode(), "", 0)
        with self._lock:
            self.calls.append(argv)
            self.running += 1
            self.most = max(self.most, self.running)
        try:
            while self.gate and not self.gate.wait(0.01):
                if cancel.is_set():
                    return CurlOutput(exit_code=1, cancelled=True)
            return self._answer(argv)
        finally:
            with self._lock:
                self.running -= 1

    def _answer(self, argv):
        url = value_of(argv, "--url")
        scheme, rest = url.split("://", 1)
        domain = rest.split("/", 1)[0].split(":")[0]
        place = value_of(argv, "--resolve") or value_of(argv, "--connect-to")
        endpoint = place.split(":", 2)[2].strip("[]") if place else ""
        if "--connect-to" in argv:
            endpoint = endpoint.rpartition(":")[0]
        reply = self.replies.get((domain, endpoint), self.replies.get(endpoint or domain, Reply()))
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        ip = reply.ip or endpoint or self.public
        data = {
            "remote_ip": ip if reply.connected else "",
            "remote_port": 443 if reply.connected else -1,
            "local_ip": "10.0.0.5",
            "time_connect": reply.ms / 4000 if reply.connected else 0,
            "time_appconnect": reply.ms / 2000 if scheme == "https" and not reply.code else 0,
            "time_total": reply.ms / 1000,
            "errormsg": reply.error or None,
            "http_code": 0 if reply.code else reply.status,
        }
        stdout = b""
        if not reply.code:
            body = (reply.body or PAGE.format(reply.title, "")).encode()
            headers = {"Content-Type": "text/html; charset=utf-8", "Content-Length": len(body)}
            headers |= reply.headers
            head = f"HTTP/1.1 {reply.status} {reply.reason}\r\n"
            head += "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n"
            stdout = head.encode() + body
            data["size_header"] = len(head.encode())
            if 300 <= reply.status < 400:
                data["redirect_url"] = reply.headers.get("Location", "")
        sent = ""
        if not reply.code:  # as curl shows the request that it sent
            path = "/" + rest.partition("/")[2]
            agent = value_of(argv, "--user-agent")
            sent = f"> GET {path} HTTP/1.1\n> Host: {domain}\n> User-Agent: {agent}\n"
            sent += "> Accept: */*\n>\n"
            data["time_starttransfer"] = reply.ms * 0.9 / 1000
        stderr = f"* Trying {ip}...\n{reply.diagnostics}\n{sent}{_MARK}{json.dumps(data)}"
        return CurlOutput(stdout, stderr, reply.code)

    @property
    def urls(self):
        return Counter(value_of(c, "--url") for c in self.calls)


def fake_probe(curl):
    return HttpProbe(curl, "curl")
