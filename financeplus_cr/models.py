from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any

@dataclass
class Exposure:
    period: str
    intermediary: str
    category: str
    facility: str
    accorded: float = 0.0
    operating_accorded: float = 0.0
    used: float = 0.0
    guaranteed: float = 0.0
    overdrawn: float = 0.0
    average_balance: float = 0.0
    source_page: int | None = None
    raw_text: str = ""

@dataclass
class Guarantee:
    period: str
    intermediary: str
    guarantor: str
    value: float = 0.0
    guaranteed_amount: float = 0.0
    joint: bool = False
    source_page: int | None = None

@dataclass
class InformationRequest:
    intermediary: str
    request_date: str
    observed_period: str
    request_type: str
    reason: str
    source_page: int | None = None

@dataclass
class Rectification:
    period: str
    intermediary: str
    description: str
    source_page: int | None = None

@dataclass
class ParsedCR:
    company: str = ""
    location: str = ""
    census_code: str = ""
    exposures: list[Exposure] = field(default_factory=list)
    guarantees: list[Guarantee] = field(default_factory=list)
    information_requests: list[InformationRequest] = field(default_factory=list)
    rectifications: list[Rectification] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
