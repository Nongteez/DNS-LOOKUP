"""Does DNS line up with Radware Cloud WAF reference data?"""

from dns_inspector.analysis.reference_data import ReferenceAnalyzer


class RadwareCloudWafAnalyzer(ReferenceAnalyzer):
    id = "radware_cwaf"
    name = "Radware Cloud WAF"
    icon = "cloud"
    description = (
        "Compare CNAME records and resolved addresses with the built-in Radware reference or with "
        "your own reference data."
    )
    note = (
        "A match shows that DNS lines up with your reference data. It does not prove that Radware "
        "Cloud WAF protects the domain."
    )
    action = "Apply Analysis"
    default_name = "Radware reference"
    provider_ids = ("radware",)
    default_provider = "radware"
