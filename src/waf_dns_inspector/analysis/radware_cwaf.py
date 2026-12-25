"""Does DNS line up with the Radware Cloud WAF reference data the user entered?

The application ships no Radware names or addresses: they would be unverified and
would become outdated without anybody noticing.
"""

from __future__ import annotations

from collections.abc import Sequence

from waf_dns_inspector.analysis.base_analyzer import (
    ConfigField,
    FieldKind,
    RuleAnalyzer,
    match_addresses,
    share_status,
)
from waf_dns_inspector.analysis.cname_rules import CnameMatcher
from waf_dns_inspector.core.subnet_matcher import SubnetMatcher
from waf_dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisStatus,
    EvidenceKind,
    RuleMatch,
)
from waf_dns_inspector.models.lookup_result import LookupResult

CNAMES, ADDRESSES = "cnames", "addresses"


class RadwareCloudWafAnalyzer(RuleAnalyzer):
    id = "radware_cwaf"
    name = "Radware Cloud WAF"
    icon = "cloud"
    description = (
        "Compare CNAME records and resolved addresses with the Radware Cloud WAF reference data "
        "that you enter."
    )
    note = (
        "A match shows that DNS lines up with your reference data. It does not prove that Radware "
        "Cloud WAF protects the domain."
    )
    match_title = "Matched Rule"
    uses_cname = True
    action = "Apply Analysis"
    default_name = "Radware reference"
    statuses = tuple(AnalysisStatus)
    fields = (
        ConfigField(
            CNAMES,
            "Expected CNAME",
            FieldKind.CNAMES,
            "A target, a pattern with *, or a chain in order (first > second). A label may follow.",
            "*.waf.example.net  Pattern\nedge.example.org  Target\n*.example.net > *.example.org",
        ),
        ConfigField(
            ADDRESSES,
            "Reference addresses",
            FieldKind.ADDRESSES,
            "One IP address or CIDR range per line; a label may follow it.",
            "192.0.2.0/24  Service range\n2001:db8::/48",
        ),
        ConfigField(
            "source",
            "Source of the reference data",
            FieldKind.TEXT,
            placeholder="For example: service onboarding document",
        ),
        ConfigField(
            "updated", "Last update of the reference data", FieldKind.DATE, placeholder="YYYY-MM-DD"
        ),
    )

    def evaluate(
        self, results: Sequence[LookupResult], rules: dict[str, tuple]
    ) -> list[AnalysisResult]:
        names = CnameMatcher(rules[CNAMES]) if rules[CNAMES] else None
        addresses = SubnetMatcher(rules[ADDRESSES]) if rules[ADDRESSES] else None
        return [self._judge(r, names, addresses) for r in results]

    @staticmethod
    def _judge(
        result: LookupResult, names: CnameMatcher | None, addresses: SubnetMatcher | None
    ) -> AnalysisResult:
        """Each kind of rule is judged only when the answer holds that kind of record."""
        matches: list[RuleMatch] = []
        found: set[AnalysisStatus] = set()
        missing: list[str] = []
        targets = result.cname_chain[1:]
        if names and targets:
            hits = names.match(targets)
            # The names between the domain and the expected target are normal, so one
            # match is enough.
            found.add(AnalysisStatus.MATCHED if hits else AnalysisStatus.NOT_MATCHED)
            for target in targets:
                rule = hits.get(target)
                matches.append(
                    RuleMatch(
                        target,
                        rule.text if rule else None,
                        rule.label if rule else "",
                        EvidenceKind.CNAME,
                    )
                )
        elif names:
            missing.append("CNAME record")
        if addresses and result.ips:
            compared = match_addresses(addresses, result.ips)
            found.add(share_status(sum(m.rule is not None for m in compared), len(compared)))
            matches += compared
        elif addresses:
            missing.append("address")
        message = ""
        if missing:
            message = f"The DNS answer has no {' and no '.join(missing)} to compare"
            message += f" ({result.dns_status.label})."
        if not found:
            status = AnalysisStatus.INSUFFICIENT_DATA
        else:
            status = found.pop() if len(found) == 1 else AnalysisStatus.MIXED
        return AnalysisResult(result.position, status, tuple(matches), message)
