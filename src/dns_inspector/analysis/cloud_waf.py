"""Which of the selected Cloud WAF providers does DNS line up with?"""

from dns_inspector.analysis.reference_data import ReferenceAnalyzer
from dns_inspector.models.analysis_result import AnalysisStatus


class CloudWafAnalyzer(ReferenceAnalyzer):
    id = "radware_cwaf"  # stored with every analysis since the module knew only Radware
    name = "Cloud WAF"
    icon = "cloud"
    description = "Compare CNAME records and resolved addresses with the providers you select."
    note = (
        "A match shows that DNS lines up with the reference data of a provider. It does not prove "
        "that its Cloud WAF protects the domain."
    )
    action = "Apply Analysis"
    default_name = "Cloud WAF provider"
    provider_ids = ("radware", "cloudflare", "aws", "azure")
    default_provider = "radware"
    combines = True
    by_provider = True
    # One provider that could not be judged leaves open whether the domain uses it.
    combine_order = (
        AnalysisStatus.MATCHED,
        AnalysisStatus.MIXED,
        AnalysisStatus.INSUFFICIENT_DATA,
        AnalysisStatus.NOT_MATCHED,
        AnalysisStatus.NOT_EVALUATED,
    )
