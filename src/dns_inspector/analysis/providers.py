"""Built-in provider references, and which providers the evidence of an analysis names.

This file is the only place with provider data. Every pattern and address range must come
from the documentation of the provider named in `source`; when nothing is documented, leave
the field empty. Nothing here is downloaded or refreshed by the application.

`tests/unit/test_providers.py` checks the definitions.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from dns_inspector.analysis.base_analyzer import RuleAnalyzer
from dns_inspector.core.errors import ValidationError
from dns_inspector.models.analysis_profile import EDITED, MANUAL
from dns_inspector.models.analysis_result import (
    AnalysisResult,
    AnalysisSession,
    AnalysisStatus,
    Reference,
    RuleMatch,
)
from dns_inspector.models.lookup_result import LookupResult


@dataclass(frozen=True, slots=True)
class ProviderPreset:
    id: str  # stored with analyses; never change it
    name: str
    title: str  # of the reference profile
    logo: str  # file in assets/providers
    services: str
    cnames: tuple[tuple[str, str], ...]  # pattern and the service it belongs to
    addresses: tuple[str, ...]
    source: str
    updated: str  # when the data was last checked against the source

    @property
    def values(self) -> dict[str, str]:
        """The same fields that a user fills in for a reference profile."""
        return {
            "provider": self.id,
            "cnames": "\n".join(f"{pattern}  {service}" for pattern, service in self.cnames),
            "addresses": "\n".join(self.addresses),
            "source": self.source,
            "updated": self.updated,
        }


PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset(
        "radware",
        "Radware",
        "Radware Cloud WAF",
        "radware.svg",
        "Cloud WAF",
        (("*.radwarecloud.net", "Cloud WAF"),),
        (),
        "Radware Cloud WAF Service Quick Start Guide (August 2019), DNS diversion example",
        "2026-12-25",
    ),
    ProviderPreset(
        "cloudflare",
        "Cloudflare",
        "Cloudflare",
        "cloudflare.png",
        "CDN / WAF",
        (("*.cdn.cloudflare.net", "CDN / WAF"),),
        (
            "173.245.48.0/20",
            "103.21.244.0/22",
            "103.22.200.0/22",
            "103.31.4.0/22",
            "141.101.64.0/18",
            "108.162.192.0/18",
            "190.93.240.0/20",
            "188.114.96.0/20",
            "197.234.240.0/22",
            "198.41.128.0/17",
            "162.158.0.0/15",
            "104.16.0.0/13",
            "104.24.0.0/14",
            "172.64.0.0/13",
            "131.0.72.0/22",
            "2400:cb00::/32",
            "2606:4700::/32",
            "2803:f800::/32",
            "2405:b500::/32",
            "2405:8100::/32",
            "2a06:98c0::/29",
            "2c0f:f248::/32",
        ),
        "cloudflare.com/ips; developers.cloudflare.com/dns/zone-setups/partial-setup/setup",
        "2026-12-25",
    ),
    ProviderPreset(
        "aws",
        "AWS",
        "AWS",
        "aws.png",
        "CloudFront / Elastic Load Balancing",
        (
            ("*.cloudfront.net", "CloudFront"),
            ("*.elb.amazonaws.com", "Elastic Load Balancing"),
            # Application and Network Load Balancers: name.elb.region.amazonaws.com
            ("*.elb.*.amazonaws.com", "Elastic Load Balancing"),
        ),
        (),
        "docs.aws.amazon.com: CloudFront Developer Guide, Elastic Load Balancing user guides",
        "2026-12-25",
    ),
    ProviderPreset(
        "azure",
        "Microsoft Azure",
        "Microsoft Azure",
        "azure.png",
        "Front Door / App Service / Public IP DNS",
        (
            ("*.azurefd.net", "Front Door"),
            ("*.azurewebsites.net", "App Service"),
            ("*.cloudapp.azure.com", "Public IP DNS"),
        ),
        (),
        "learn.microsoft.com: Front Door endpoints, App Service domains, Public IP addresses",
        "2026-12-25",
    ),
)
_BY_ID = {preset.id: preset for preset in PRESETS}


def provider_preset(provider_id: str) -> ProviderPreset | None:
    return _BY_ID.get(provider_id)


# -- several references in one analysis -------------------------------------------------------

# The most telling outcome wins: a domain that lines up with one provider is not "Mixed" only
# because it does not line up with the others.
_ORDER = (
    AnalysisStatus.MATCHED,
    AnalysisStatus.MIXED,
    AnalysisStatus.NOT_MATCHED,
    AnalysisStatus.INSUFFICIENT_DATA,
    AnalysisStatus.NOT_EVALUATED,
)


def analyze_references(
    module: RuleAnalyzer, results: Sequence[LookupResult], references: Sequence[Reference]
) -> list[AnalysisResult]:
    """Judge every result against each reference on its own, then combine the outcomes."""
    if len(references) == 1:
        return module.analyze(results, references[0].values)
    judged = []
    for reference in references:
        try:
            judged.append(module.analyze(results, reference.values))
        except ValidationError as exc:
            raise ValidationError(f"{reference.name}: {exc}") from exc
    return [_combine(references, found) for found in zip(*judged, strict=True)]


def _combine(references: Sequence[Reference], found: Sequence[AnalysisResult]) -> AnalysisResult:
    status = min((r.status for r in found), key=_ORDER.index)
    # The first reference is the one the analysis is named after; its matches need no mark.
    marked = [
        replace(m, reference=reference.id if index else "")
        for index, (reference, result) in enumerate(zip(references, found, strict=True))
        for m in result.matches
    ]
    hits = [m for m in marked if m.rule is not None]
    known = {(m.kind, m.value) for m in hits}
    others = {(m.kind, m.value): replace(m, reference="") for m in marked if m.rule is None}
    matches = (*hits, *(m for key, m in others.items() if key not in known))
    message = "\n".join(
        f"{reference.name}: {result.status.label}"
        + (f". {result.message}" if result.message else "")
        for reference, result in zip(references, found, strict=True)
    )
    return AnalysisResult(found[0].position, status, matches, message)


# -- providers named by the evidence ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ProviderMatch:
    """A provider whose reference data matched something in one DNS answer."""

    name: str
    provider_id: str  # empty for a provider that exists only in the user's reference
    logo: str  # image the user added, or empty
    references: tuple[str, ...]
    evidence: tuple[RuleMatch, ...]
    sources: tuple[str, ...] = ()

    @property
    def services(self) -> list[str]:
        """Only what a documented host name shows; an address does not name a service."""
        preset = provider_preset(self.provider_id)
        documented = {pattern for pattern, _ in preset.cnames} if preset else set()
        labels = (m.label for m in self.evidence if m.rule in documented and m.label)
        return list(dict.fromkeys(labels))


def find_providers(
    module: RuleAnalyzer, session: AnalysisSession, result: AnalysisResult
) -> list[ProviderMatch]:
    """The providers with matching evidence. Choosing a reference alone names nobody."""
    if not module.provider_ids:
        return []
    found: dict[str, ProviderMatch] = {}
    for index, reference in enumerate(session.all_references):
        if reference.values.get(MANUAL):
            continue  # the user chose not to name a provider, whatever the rules look like
        mark = reference.id if index else ""
        evidence = tuple(m for m in result.matches if m.rule is not None and m.reference == mark)
        if not evidence:
            continue
        provider_id = reference.values.get("provider", module.default_provider)
        preset = provider_preset(provider_id)
        key = provider_id if preset else f"reference {reference.id}"
        logo = reference.values.get("logo", "")
        text = reference.values.get("source", "").strip()
        source = (text,) if text else ()
        if before := found.get(key):
            found[key] = replace(
                before,
                logo=before.logo or logo,
                references=(*before.references, reference.name),
                evidence=(*before.evidence, *evidence),
                sources=tuple(dict.fromkeys((*before.sources, *source))),
            )
        else:
            name = preset.name if preset else reference.values.get(EDITED) or reference.name
            found[key] = ProviderMatch(
                name, preset.id if preset else "", logo, (reference.name,), evidence, source
            )
    return list(found.values())
