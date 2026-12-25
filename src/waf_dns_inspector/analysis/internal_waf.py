"""Do resolved addresses belong to the Internal WAF networks of the user?"""

from waf_dns_inspector.analysis.base_analyzer import AddressAnalyzer, ConfigField, FieldKind


class InternalWafAnalyzer(AddressAnalyzer):
    id = "internal_waf"  # also written by migration 0003
    name = "Internal WAF"
    icon = "shield"
    description = "Compare the resolved addresses with the subnets of your Internal WAF."
    note = (
        "A match shows that DNS points to a configured Internal WAF network. It does not prove "
        "that web traffic passes through the WAF."
    )
    match_title = "Matched Subnet"
    default_name = "Internal WAF subnets"
    fields = (
        ConfigField(
            AddressAnalyzer.ADDRESSES,
            "Internal WAF subnets",
            FieldKind.ADDRESSES,
            "One CIDR range or IP address per line; a label may follow it.",
            "192.0.2.0/24  Primary site\n198.51.100.7\n2001:db8::/48",
        ),
    )
