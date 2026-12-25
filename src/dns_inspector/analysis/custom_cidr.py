"""Compare DNS answers with a provider preset or with the user's own reference data."""

from __future__ import annotations

from collections.abc import Sequence

from dns_inspector.analysis.base_analyzer import judge_addresses
from dns_inspector.analysis.reference_data import ADDRESSES, CNAMES, ReferenceAnalyzer
from dns_inspector.models.analysis_result import AnalysisResult
from dns_inspector.models.lookup_result import LookupResult


class CustomAnalyzer(ReferenceAnalyzer):
    id = "custom_cidr"  # stored with older data, from when it knew only addresses
    name = "Custom Analysis"
    icon = "list-checks"
    description = "Compare the DNS answers with a provider preset or your own reference data."
    note = (
        "A match shows that DNS lines up with the reference data. It says nothing about the "
        "traffic, and does not prove that a security service is active."
    )
    default_name = "Reference list"
    provider_ids = ("radware", "cloudflare", "aws", "azure")
    combines = True

    def evaluate(
        self, results: Sequence[LookupResult], rules: dict[str, tuple]
    ) -> list[AnalysisResult]:
        """A list of addresses alone is judged as it always was: no address, Not Evaluated."""
        if not rules[CNAMES]:
            return judge_addresses(results, rules[ADDRESSES])
        return super().evaluate(results, rules)
