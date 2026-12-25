"""Profile and execution settings."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, ClassVar


class DnsMode(StrEnum):
    SYSTEM = "system"
    CUSTOM = "custom"


@dataclass(frozen=True, slots=True)
class DnsConfig:
    mode: DnsMode = DnsMode.SYSTEM
    server: str = ""

    @property
    def explicit_server(self) -> str | None:
        return self.server if self.mode is DnsMode.CUSTOM and self.server else None

    def describe(self) -> str:
        return f"Custom: {self.server}" if self.explicit_server else "System default"

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode.value, "server": self.server}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DnsConfig:
        return cls(DnsMode(data["mode"]), data.get("server", ""))


@dataclass(frozen=True, slots=True)
class ExecutionSettings:
    query_delay_ms: int = 1000
    timeout_s: int = 5
    workers: int = 1
    retries: int = 1
    retry_delay_ms: int = 1000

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

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(slots=True)
class Profile:
    id: str
    name: str
    domain_text: str = ""
    subnet_text: str = ""
    dns: DnsConfig = field(default_factory=DnsConfig)
    settings: ExecutionSettings = field(default_factory=ExecutionSettings)
    domain_count: int = 0
    subnet_count: int = 0
    created_at: str = ""
    updated_at: str = ""
