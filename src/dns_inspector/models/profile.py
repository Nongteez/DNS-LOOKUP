"""Profile and execution settings."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import ClassVar

from dns_inspector.models.resolver import DnsConfig


@dataclass(frozen=True, slots=True)
class ExecutionSettings:
    query_delay_ms: int = 1000
    timeout_s: int = 5
    workers: int = 1
    retries: int = 1
    retry_delay_ms: int = 1000
    # Stored with the settings, so profiles and inspections written before it existed read as
    # True, which is what they did.
    remove_duplicates: bool = True
    # The same for reading host names from web addresses. Profiles without it start with it on.
    normalize_urls: bool = True
    # The same for the delay between queries. `query_delay_ms` is kept while it is off.
    use_query_delay: bool = True

    LIMITS: ClassVar[dict[str, tuple[int, int]]] = {
        "query_delay_ms": (0, 10_000),
        "timeout_s": (1, 60),
        "workers": (1, 10),
        "retries": (0, 3),
        "retry_delay_ms": (0, 10_000),
    }

    def __post_init__(self) -> None:
        for name, (low, high) in self.LIMITS.items():
            value = getattr(self, name)
            if not isinstance(value, int) or not low <= value <= high:
                raise ValueError(f"{name} must be between {low} and {high}")

    @property
    def query_interval_s(self) -> float:
        """The wait between two query starts that a run applies."""
        return self.query_delay_ms / 1000 if self.use_query_delay else 0.0

    def to_dict(self) -> dict[str, int | bool]:
        return asdict(self)


@dataclass(slots=True)
class Profile:
    id: str
    name: str
    domain_text: str = ""
    dns: DnsConfig = field(default_factory=DnsConfig)
    settings: ExecutionSettings = field(default_factory=ExecutionSettings)
    domain_count: int = 0
    created_at: str = ""
    updated_at: str = ""
