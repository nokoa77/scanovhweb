from dataclasses import asdict, dataclass, field
from typing import Any

from .criteria import optional_float
from .disks import normalize_disk_types


@dataclass
class ReferenceConfig:
    cores: int = 6
    threads: int = 12
    ram_gb: int = 32
    disks: str = "2x512 SSD NVMe"
    cpu_frequency: str = "3,3-4,5"
    cpu_model: str = "Xeon-E 2136"
    price_ttc: float = 42.76
    installation_ht: float | None = None
    installation_ttc: float | None = None
    server_preferences: str = ""

    def __post_init__(self) -> None:
        for name in ("price_ttc", "installation_ht", "installation_ttc"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} doit être positif ou nul")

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
            installation_ht=optional_float(data.get("installation_ht")),
            installation_ttc=optional_float(data.get("installation_ttc")),
            server_preferences=str(data.get("server_preferences", "") or ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EmailSettings:
    enabled: bool | None = None
    to_address: str | None = None
    auto_enabled: bool = True
    manual_enabled: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EmailSettings":
        def boolean(key: str, default: bool) -> bool:
            value = data.get(key, default)
            if isinstance(value, str):
                return value.strip().lower() in {"1", "true", "yes", "on"}
            return bool(value)

        enabled = data.get("enabled")
        to_address = data.get("to_address")
        return cls(
            enabled=None if enabled is None else boolean("enabled", False),
            to_address=None if to_address is None else str(to_address),
            auto_enabled=boolean("auto_enabled", True),
            manual_enabled=boolean("manual_enabled", True),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Filters:
    id: str = "france_8_16"
    name: str = "France + 8c/16t"
    countries: list[str] = field(default_factory=lambda: ["FR"])
    cores: int | None = 8
    threads: int | None = 16
    max_price_ttc: float | None = None
    min_ram_gb: float | None = None
    max_ram_gb: float | None = None
    min_cpu_frequency_ghz: float | None = None
    max_cpu_frequency_ghz: float | None = None
    max_installation_ttc: float | None = None
    max_recurring_price_ttc: float | None = None
    custom: bool = False
    disk_types: list[str] = field(default_factory=list)
    exclude_disk_types: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        for name in (
            "max_price_ttc",
            "min_ram_gb",
            "max_ram_gb",
            "min_cpu_frequency_ghz",
            "max_cpu_frequency_ghz",
            "max_installation_ttc",
            "max_recurring_price_ttc",
        ):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} doit être positif ou nul")
        if (
            self.min_ram_gb is not None
            and self.max_ram_gb is not None
            and self.min_ram_gb > self.max_ram_gb
        ):
            raise ValueError("La RAM minimale doit être inférieure ou égale à la maximale")
        if (
            self.min_cpu_frequency_ghz is not None
            and self.max_cpu_frequency_ghz is not None
            and self.min_cpu_frequency_ghz > self.max_cpu_frequency_ghz
        ):
            raise ValueError(
                "La fréquence CPU minimale doit être inférieure ou égale à la maximale"
            )

    @classmethod
    def france_8_16(cls) -> "Filters":
        return cls()

    @classmethod
    def france_all(cls) -> "Filters":
        return cls(
            id="france_all",
            name="Tous les serveurs France",
            cores=None,
            threads=None,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Filters":
        cores = data.get("cores", 8)
        threads = data.get("threads", 16)
        return cls(
            id=str(data.get("id", "france_8_16")),
            name=str(data.get("name", "France + 8c/16t")),
            countries=[str(country) for country in data.get("countries", ["FR"])],
            cores=int(cores) if cores is not None else None,
            threads=int(threads) if threads is not None else None,
            max_price_ttc=optional_float(data.get("max_price_ttc")),
            min_ram_gb=optional_float(data.get("min_ram_gb")),
            max_ram_gb=optional_float(data.get("max_ram_gb")),
            min_cpu_frequency_ghz=optional_float(
                data.get("min_cpu_frequency_ghz")
            ),
            max_cpu_frequency_ghz=optional_float(
                data.get("max_cpu_frequency_ghz")
            ),
            max_installation_ttc=optional_float(data.get("max_installation_ttc")),
            max_recurring_price_ttc=optional_float(
                data.get("max_recurring_price_ttc")
            ),
            custom=bool(data.get("custom", False)),
            disk_types=normalize_disk_types(data.get("disk_types")),
            exclude_disk_types=normalize_disk_types(data.get("exclude_disk_types")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScanSchedule:
    enabled: bool = True
    start_hour: int = 9
    end_hour: int = 18
    interval_hours: int = 3
    minute: int = 0
    second_enabled: bool = False
    second_start_hour: int = 17
    second_end_hour: int = 23
    second_interval_hours: int = 3
    second_minute: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.start_hour <= 23:
            raise ValueError("L’heure de début doit être entre 0 et 23")
        if not 0 <= self.end_hour <= 23:
            raise ValueError("L’heure de fin doit être entre 0 et 23")
        if self.start_hour > self.end_hour:
            raise ValueError("L’heure de début doit précéder l’heure de fin")
        if not 1 <= self.interval_hours <= 24:
            raise ValueError("L’intervalle doit être entre 1 et 24 heures")
        if not 0 <= self.minute <= 59:
            raise ValueError("La minute doit être entre 0 et 59")
        if not 0 <= self.second_start_hour <= 23:
            raise ValueError("L’heure de début du second passage doit être entre 0 et 23")
        if not 0 <= self.second_end_hour <= 23:
            raise ValueError("L’heure de fin du second passage doit être entre 0 et 23")
        if self.second_start_hour > self.second_end_hour:
            raise ValueError("L’heure de début du second passage doit précéder sa fin")
        if not 1 <= self.second_interval_hours <= 24:
            raise ValueError("L’intervalle du second passage doit être entre 1 et 24 heures")
        if not 0 <= self.second_minute <= 59:
            raise ValueError("La minute du second passage doit être entre 0 et 59")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScanSchedule":
        return cls(
            enabled=bool(data.get("enabled", True)),
            start_hour=int(data.get("start_hour", 9)),
            end_hour=int(data.get("end_hour", 18)),
            interval_hours=int(data.get("interval_hours", 3)),
            minute=int(data.get("minute", 0)),
            second_enabled=bool(data.get("second_enabled", False)),
            second_start_hour=int(data.get("second_start_hour", 17)),
            second_end_hour=int(data.get("second_end_hour", 23)),
            second_interval_hours=int(data.get("second_interval_hours", 3)),
            second_minute=int(data.get("second_minute", 0)),
        )

    def hours(self) -> set[int]:
        return set(range(self.start_hour, self.end_hour + 1, self.interval_hours))

    def second_hours(self) -> set[int]:
        return set(
            range(
                self.second_start_hour,
                self.second_end_hour + 1,
                self.second_interval_hours,
            )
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
    cpu_frequency: str = ""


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
    cpu_frequency: str = ""
    llm_analysis: str | None = None
    installation_ht: float | None = None
    installation_ttc: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def variant_price_sort_key(variant) -> tuple:
    if isinstance(variant, dict):
        value = variant.get
    else:
        def value(key):
            return getattr(variant, key, None)

    price = value("price_ttc")
    return (
        price is None,
        price if price is not None else 0,
        value("server") or "",
        value("ram") or "",
        value("disks") or "",
        value("location") or "",
    )


@dataclass
class ScanReport:
    scanned_at: str
    variants: list[OfferVariant]
    warnings: list[str]
    new_keys: list[str]
    auto: bool = False
    identical: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "scanned_at": self.scanned_at,
            "auto": self.auto,
            "identical": self.identical,
            "warnings": self.warnings,
            "new_keys": self.new_keys,
            "variants": [variant.to_dict() for variant in self.variants],
        }
