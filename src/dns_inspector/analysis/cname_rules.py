"""Rules for names in a CNAME chain: exact targets, wildcards and ordered chains."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from dns_inspector.core.errors import ValidationError
from dns_inspector.core.validators import normalize_domain, split_lines
from dns_inspector.models.subnet import LineIssue

MAX_WILDCARDS = 2  # keeps matching fast for any input
MAX_LINKS = 5
MAX_RULES = 1000
_LAST = re.compile(r"(?P<name>[^\s,;#]+)[\s,;#]*(?P<label>.*)")


@dataclass(frozen=True, slots=True)
class CnameRule:
    """One or more name patterns that must appear in the chain in this order."""

    parts: tuple[str, ...]
    label: str = ""

    @property
    def text(self) -> str:
        return " > ".join(self.parts)


@lru_cache(maxsize=32)  # the same rules judge every application
def parse_cname_rules(
    text: str,
) -> tuple[tuple[CnameRule, ...], tuple[LineIssue, ...], tuple[LineIssue, ...]]:
    """Read one rule per line: `name`, `*.name` or `first > second`, then a label.

    Returns rules, errors and duplicates.
    """
    rules: list[CnameRule] = []
    errors: list[LineIssue] = []
    duplicates: list[LineIssue] = []
    seen: set[tuple[str, ...]] = set()
    for number, line in enumerate(split_lines(text), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        *first, last = (part.strip() for part in stripped.split(">"))
        match = _LAST.match(last)
        try:
            if len(first) >= MAX_LINKS:
                raise ValidationError(f"Use at most {MAX_LINKS} names in a chain")
            parts = tuple(_pattern(p) for p in [*first, match["name"] if match else ""])
        except ValidationError as exc:
            errors.append(LineIssue(number, stripped, str(exc)))
            continue
        if parts in seen:
            duplicates.append(LineIssue(number, stripped, "This rule is already listed"))
            continue
        if len(rules) == MAX_RULES:
            errors.append(LineIssue(number, stripped, f"Use at most {MAX_RULES:,} rules"))
            break
        seen.add(parts)
        rules.append(CnameRule(parts, match["label"].strip() if match else ""))
    return tuple(rules), tuple(errors), tuple(duplicates)


def _pattern(text: str) -> str:
    if not text:
        raise ValidationError("A name is missing")
    if text.count("*") > MAX_WILDCARDS:
        raise ValidationError(f"Use at most {MAX_WILDCARDS} wildcards in a name")
    if not text.isascii():
        raise ValidationError("Enter the ASCII form (xn--) of this name")
    name = text.lower().removesuffix(".")
    if len([part for part in name.split(".") if "*" not in part]) < 2:
        raise ValidationError(f"{text!r} is too general; use for example *.example.net")
    normalize_domain(name.replace("*", "x"))
    return name


class CnameMatcher:
    def __init__(self, rules: Sequence[CnameRule]) -> None:
        self._rules = [(rule, [_compile(p) for p in rule.parts]) for rule in rules]

    def match(self, targets: Sequence[str]) -> dict[str, CnameRule]:
        """The names that satisfied a rule. The first matching rule wins for each name."""
        found: dict[str, CnameRule] = {}
        for rule, patterns in self._rules:
            for name in _in_order(patterns, targets):
                found.setdefault(name, rule)
        return found


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(re.escape(pattern).replace(r"\*", r"[a-z0-9_.-]+"))


def _in_order(patterns: Sequence[re.Pattern[str]], targets: Sequence[str]) -> list[str]:
    if len(patterns) == 1:
        return [t for t in targets if patterns[0].fullmatch(t.lower())]
    names: list[str] = []
    remaining = iter(targets)
    for pattern in patterns:
        name = next((t for t in remaining if pattern.fullmatch(t.lower())), None)
        if name is None:
            return []
        names.append(name)
    return names
