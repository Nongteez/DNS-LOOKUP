"""Does DNS line up with Radware Cloud WAF reference data?"""

from dns_inspector.analysis.reference_data import ReferenceAnalyzer


class RadwareCloudWafAnalyzer(ReferenceAnalyzer):
    id = "radware_cwaf"
    name = "Radware Cloud WAF"
    icon = "cloud"
    description = (
        "Compare CNAME records and resolved addresses with a reference, or with rules that you "
        "enter yourself."
    )
    note = (
        "A match shows that DNS lines up with the reference data. It does not prove that Radware "
        "Cloud WAF protects the domain."
    )
    action = "Apply Analysis"
    default_name = "Radware reference"
    provider_ids = ("radware", "cloudflare", "aws", "azure")
    default_provider = "radware"
