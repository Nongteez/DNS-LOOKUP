"""Ask one resolver for one domain: retries, rate limiting and WAF classification."""

from __future__ import annotations

from dataclasses import replace

from waf_dns_inspector.core.clock import utc_now
from waf_dns_inspector.core.dns_resolver import Lookup, NslookupResolver
from waf_dns_inspector.core.rate_limiter import ExecutionControl, RateLimiter
from waf_dns_inspector.core.subnet_matcher import SubnetMatcher, classify
from waf_dns_inspector.models.inspection import InspectionSession
from waf_dns_inspector.models.lookup_result import DnsStatus, LookupResult, WafStatus, attempt_text

_UNRESOLVED = (DnsStatus.NXDOMAIN, DnsStatus.NO_RECORDS)


class LookupService:
    """Shared by all workers of one inspection."""

    def __init__(
        self,
        resolver: NslookupResolver,
        session: InspectionSession,
        control: ExecutionControl,
        limiter: RateLimiter | None = None,
    ) -> None:
        self._resolver = resolver
        self._matcher = SubnetMatcher(session.subnets)
        self._settings = session.settings
        self._control = control
        self._limiter = limiter or RateLimiter(session.settings.query_delay_ms / 1000)

    def inspect(self, pending: LookupResult) -> LookupResult:
        best: Lookup | None = None
        retries = 0
        earlier: list[str] = []
        for attempt in range(self._settings.retries + 1):
            if attempt and self._control.cancel_event.wait(self._settings.retry_delay_ms / 1000):
                break
            lookup = self._resolver.lookup(
                pending.domain,
                pending.requested_server or None,
                self._settings.timeout_s,
                self._control.cancel_event,
                lambda: self._limiter.acquire(self._control),
            )
            if lookup.parsed.status is DnsStatus.CANCELLED and best:
                break  # keep the real failure rather than the cancelled retry
            if best:
                raw = attempt_text("  &&  ".join(best.commands), best.stdout, best.stderr)
                earlier.append(f"[Attempt {attempt}: {best.parsed.status.label}]\n{raw}")
            best, retries = lookup, attempt
            if not lookup.parsed.status.is_transient:
                break
        assert best is not None
        result = self._to_result(pending, best, retries)
        result.earlier_output = "\n\n".join(earlier)
        return result

    def _to_result(self, pending: LookupResult, lookup: Lookup, retries: int) -> LookupResult:
        parsed = lookup.parsed
        matches = self._matcher.match_all(parsed.addresses)
        if parsed.status is DnsStatus.CANCELLED:
            status = WafStatus.CANCELLED
        elif not self._matcher.has_rules:
            status = WafStatus.NOT_EVALUATED
        elif parsed.status is DnsStatus.RESOLVED:
            status = classify(matches)
        elif parsed.status in _UNRESOLVED:
            status = WafStatus.UNRESOLVED
        else:
            status = WafStatus.ERROR
        return replace(
            pending,
            waf_status=status,
            dns_status=parsed.status,
            server_name=parsed.server_name,
            server_ip=parsed.server_ip,
            ips=matches,
            cname_chain=parsed.cname_chain,
            command="  &&  ".join(lookup.commands),
            stdout=lookup.stdout,
            stderr=lookup.stderr,
            exit_code=lookup.exit_code,
            duration_ms=lookup.duration_ms,
            timestamp=utc_now(),
            retry_count=retries,
            message=lookup.message,
        )
