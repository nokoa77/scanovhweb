from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class ReferenceConfig:
    cores: int = 6
    threads: int = 12
    ram_gb: int = 32
    disks: str = "2x512 SSD NVMe"
    cpu_frequency: str = "3,3-4,5"
    cpu_model: str = "Xeon-E 2136"
    price_ttc: float = 42.76

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReferenceConfig":
        return cls(
            cores=int(data.get("cores", 6)),
            threads=int(data.get("threads", 12)),
            ram_gb=int(data.get("ram_gb", 32)),
            disks=str(data.get("disks", "2x512 SSD NVMe")),
            cpu_frequency=str(data.get("cpu_frequency", "3,3-4,5")),
            cpu_model=str(data.get("cpu_model", "Xeon-E 2136")),
            price_ttc=float(data.get("price_ttc", 42.76)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Filters:
    cores_8_16: bool = True
    under_60: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Filters":
        return cls(
            cores_8_16=bool(data.get("cores_8_16", True)),
            under_60=bool(data.get("under_60", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CatalogOffer:
    id: str
    name: str
    cpu_model: str
    cores: int
    threads: int
    page_url: str
    plan_prices: dict[str, dict[str, float | None]]


@dataclass
class OfferVariant:
    key: str
    server: str
    cpu_model: str
    cores: int
    threads: int
    ram: str
    disks: str
    plan_code: str
    configuration: str
    location: str
    availability: str
    price_ht: float | None
    price_ttc: float | None
    page_url: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScanReport:
    scanned_at: str
    variants: list[OfferVariant]
    warnings: list[str]
    new_keys: list[str]
    auto: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "scanned_at": self.scanned_at,
            "auto": self.auto,
            "warnings": self.warnings,
            "new_keys": self.new_keys,
            "variants": [variant.to_dict() for variant in self.variants],
        }
