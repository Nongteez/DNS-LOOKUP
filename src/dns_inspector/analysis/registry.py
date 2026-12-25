"""All analysis modules, in the order of the navigation.

Modules are part of the application. Code is never loaded from files or settings.
"""

from __future__ import annotations

from dns_inspector.analysis.base_analyzer import AnalysisModule, RuleAnalyzer
from dns_inspector.analysis.custom_cidr import CustomAnalyzer
from dns_inspector.analysis.dns_comparison import ResolverComparison
from dns_inspector.analysis.internal_waf import InternalWafAnalyzer
from dns_inspector.analysis.radware_cwaf import RadwareCloudWafAnalyzer
from dns_inspector.analysis.side_by_side import DnsComparison
from dns_inspector.core.errors import ValidationError

MODULES: tuple[AnalysisModule, ...] = (
    InternalWafAnalyzer(),
    RadwareCloudWafAnalyzer(),
    DnsComparison(),
    CustomAnalyzer(),
    ResolverComparison(),
)
RULE_MODULES: tuple[RuleAnalyzer, ...] = tuple(m for m in MODULES if isinstance(m, RuleAnalyzer))


def rule_module(module_id: str) -> RuleAnalyzer:
    for module in RULE_MODULES:
        if module.id == module_id:
            return module
    raise ValidationError("This version does not know the analysis module of this data.")


def module_name(module_id: str) -> str:
    return next((m.name for m in MODULES if m.id == module_id), module_id)
