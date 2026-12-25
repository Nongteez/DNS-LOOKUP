"""Compare resolved addresses with any list of addresses and networks."""

from waf_dns_inspector.analysis.base_analyzer import AddressAnalyzer, ConfigField, FieldKind


class CustomAnalyzer(AddressAnalyzer):
    id = "custom_cidr"
    name = "Custom Analysis"
    icon = "list-checks"
    description = "Compare the resolved addresses with your own list of addresses and networks."
    note = (
        "A match shows that a resolved address is in your list. It says nothing about the traffic "
        "to that address."
    )
    match_title = "Matched Rule"
    default_name = "Reference list"
    fields = (
        ConfigField(
            AddressAnalyzer.ADDRESSES,
            "Reference addresses",
            FieldKind.ADDRESSES,
            "One IP address or CIDR range per line; a label may follow it.",
            "192.0.2.0/24  Office\n198.51.100.7  Partner\n2001:db8::/48",
        ),
    )
