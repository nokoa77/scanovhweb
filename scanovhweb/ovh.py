import json
import re
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .catalog import parse_catalog
from .criteria import cpu_frequency_matches
from .disks import disk_types_from_fqn, disk_types_from_text, disk_types_match
from .models import Filters, OfferVariant, variant_price_sort_key
from .pricing import PricingCatalog

LOCATIONS = {
    "gra": "Gravelines",
    "rbx": "Roubaix",
    "sbg": "Strasbourg",
    "par": "Paris",
    "eu-west-par-a": "Paris",
    "fra": "Frankfurt",
    "hil": "Hilden",
    "lon": "Londres",
    "waw": "Varsovie",
}
COUNTRIES = {
    "gra": "FR",
    "rbx": "FR",
    "sbg": "FR",
    "par": "FR",
    "eu-west-par-a": "FR",
    "fra": "DE",
    "hil": "DE",
    "lon": "GB",
    "waw": "PL",
}


def is_orderable(value: str) -> bool:
    normalized = (value or "").lower()
    if normalized == "available":
        return True
    return re.fullmatch(r"\d+h(?:-(?:low|high))?", normalized, re.IGNORECASE) is not None


def _format_size(size_gb: int) -> str:
    if size_gb >= 1000:
        value = f"{size_gb / 1000:.2f}".rstrip("0").rstrip(".").replace(".", ",")
        return f"{value} To"
    return f"{size_gb} Go"


def ram_gb_from_fqn(fqn: str) -> float | None:
    match = re.search(r"\.ram-(\d+(?:[.,]\d+)?)(g|tb)", fqn, re.IGNORECASE)
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    if match.group(2).lower() == "tb":
        value *= 1024
    return value


def parse_configuration(fqn: str) -> tuple[str, str]:
    ram_value = ram_gb_from_fqn(fqn)
    ram = f"{ram_value:g} Go".replace(".", ",") if ram_value is not None else "Non précisé"

    disks: list[str] = []
    for disk_match in re.finditer(r"(\d+)x(\d+)(nvme|ssd|sata|sa)?", fqn, re.IGNORECASE):
        count = int(disk_match.group(1))
        size = int(disk_match.group(2))
        kind = (disk_match.group(3) or "").upper()
        if kind == "NVME":
            kind = "NVMe"
        elif kind in {"SA", "SATA"}:
            kind = "SATA"
        elif kind == "SSD":
            kind = "SSD"
        else:
            kind = ""
        label = f"{count} × {_format_size(size)}"
        if kind:
            label += f" {kind}"
        disks.append(label)

    return ram, ", ".join(disks) if disks else "Non précisé"


class OVHClient:
    def __init__(
        self,
        catalog_url: str = "https://eco.ovhcloud.com/fr/",
        api_base_url: str = "https://www.ovh.com/engine/api/",
        order_catalog_url: str = "https://www.ovh.com/engine/api/order/catalog/public/eco?ovhSubsidiary=FR",
        timeout: int = 30,
        fetcher=None,
    ):
        self.catalog_url = catalog_url
        self.api_base_url = api_base_url
        self.order_catalog_url = order_catalog_url
        self.timeout = timeout
        self.fetcher = fetcher or self._fetch_url
        self._pricing_catalog: PricingCatalog | None = None

    def _fetch_url(self, url: str) -> bytes:
        request = Request(url, headers={"User-Agent": "scanovhweb/1.0"})
        with urlopen(request, timeout=self.timeout) as response:
            return response.read()

    def _json(self, url: str):
        return json.loads(self.fetcher(url).decode("utf-8"))

    def _get_pricing_catalog(self) -> PricingCatalog:
        if self._pricing_catalog is None:
            self._pricing_catalog = PricingCatalog(self._json(self.order_catalog_url))
        return self._pricing_catalog

    def _plan_url(self, plan_code: str) -> str:
        query = urlencode({"excludeDatacenters": "false", "planCode": plan_code})
        return f"{self.api_base_url}dedicated/server/datacenter/availabilities?{query}"

    def _quantity_url(self, fqn: str, datacenter: str) -> str:
        encoded_fqn = quote(fqn, safe="")
        encoded_datacenter = quote(datacenter, safe="")
        return (
            f"{self.api_base_url}dedicated/server/availabilities/fqn/"
            f"{encoded_fqn}/datacenter/{encoded_datacenter}?quantity=1"
        )

    @staticmethod
    def _cpu_matches(offer, filters: Filters) -> bool:
        if filters.cores is not None and offer.cores != filters.cores:
            return False
        if filters.threads is not None and offer.threads != filters.threads:
            return False
        return True

    @classmethod
    def _plan_matches_filters(cls, offer, prices, filters: Filters) -> bool:
        if not cls._cpu_matches(offer, filters):
            return False
        if filters.max_price_ttc is not None:
            base_ttc = prices.get("ttc")
            if base_ttc is not None and base_ttc > filters.max_price_ttc:
                return False
        return True

    @classmethod
    def _variant_matches_filters(
        cls,
        offer,
        prices,
        filters: Filters,
        ram_gb: float | None = None,
        disk_types=None,
        installation_ttc: float | None = None,
    ) -> bool:
        if not cls._cpu_matches(offer, filters):
            return False
        if not cpu_frequency_matches(
            getattr(offer, "cpu_frequency", ""),
            filters.min_cpu_frequency_ghz,
            filters.max_cpu_frequency_ghz,
        ):
            return False
        if filters.max_price_ttc is not None:
            price_ttc = prices.get("ttc")
            if price_ttc is None or price_ttc > filters.max_price_ttc:
                return False
        if filters.max_recurring_price_ttc is not None:
            price_ttc = prices.get("ttc")
            if price_ttc is None or price_ttc > filters.max_recurring_price_ttc:
                return False
        if filters.max_installation_ttc is not None:
            if (
                installation_ttc is None
                or installation_ttc > filters.max_installation_ttc
            ):
                return False
        if filters.min_ram_gb is not None:
            if ram_gb is None or ram_gb < filters.min_ram_gb:
                return False
        if filters.max_ram_gb is not None:
            if ram_gb is None or ram_gb > filters.max_ram_gb:
                return False
        if not disk_types_match(
            disk_types,
            getattr(filters, "disk_types", []),
            getattr(filters, "exclude_disk_types", []),
        ):
            return False
        return True

    def scan(
        self, filters: Filters, progress=None
    ) -> tuple[list[OfferVariant], list[str]]:
        document = self.fetcher(self.catalog_url).decode("utf-8")
        offers = parse_catalog(document)
        if progress:
            progress(f"Catalogue analysé : {len(offers)} offres")
        variants: list[OfferVariant] = []
        warnings: list[str] = []
        quantity_cache: dict[str, dict | None] = {}
        try:
            pricing_catalog = self._get_pricing_catalog()
        except Exception as exc:
            warnings.append(f"Catalogue de prix : {exc}")
            pricing_catalog = None

        for offer in offers:
            for plan_code, prices in offer.plan_prices.items():
                if not self._plan_matches_filters(offer, prices, filters):
                    continue
                if progress:
                    progress(f"Vérification de {offer.name} / {plan_code}")
                try:
                    configurations = self._json(self._plan_url(plan_code))
                except Exception as exc:
                    warnings.append(f"{plan_code} : {exc}")
                    continue

                for configuration in configurations:
                    fqn = configuration.get("fqn", "")
                    if not fqn:
                        continue
                    ram, disks = parse_configuration(fqn)
                    ram_gb = ram_gb_from_fqn(fqn)
                    configuration_prices = prices
                    configuration_installation = None
                    if pricing_catalog is not None:
                        computed_prices = pricing_catalog.price_for_fqn(fqn)
                        if computed_prices is not None:
                            configuration_prices = computed_prices
                        computed_installation = pricing_catalog.installation_for_fqn(fqn)
                        if computed_installation is not None:
                            configuration_installation = computed_installation
                    disk_types = disk_types_from_fqn(fqn) | disk_types_from_text(disks)
                    if not self._variant_matches_filters(
                        offer,
                        configuration_prices,
                        filters,
                        ram_gb,
                        disk_types,
                        (
                            configuration_installation.get("ttc")
                            if configuration_installation
                            else None
                        ),
                    ):
                        continue
                    for datacenter in configuration.get("datacenters", []):
                        datacenter_code = datacenter.get("datacenter", "")
                        location = LOCATIONS.get(datacenter_code)
                        country = COUNTRIES.get(datacenter_code)
                        if not location or not country or not is_orderable(
                            datacenter.get("availability", "")
                        ):
                            continue
                        if filters.countries and country not in filters.countries:
                            continue

                        cache_key = f"{fqn}|{datacenter_code}"
                        if cache_key not in quantity_cache:
                            try:
                                quantities = self._json(
                                    self._quantity_url(fqn, datacenter_code)
                                )
                                quantity_cache[cache_key] = (
                                    quantities[0] if quantities else None
                                )
                            except Exception as exc:
                                warnings.append(f"{fqn} / {datacenter_code} : {exc}")
                                quantity_cache[cache_key] = None

                        quantity = quantity_cache[cache_key]
                        if (
                            not quantity
                            or (quantity.get("quantity") or 0) <= 0
                            or not is_orderable(quantity.get("availability", ""))
                        ):
                            continue

                        key = f"{offer.id}|{plan_code}|{fqn}|{datacenter_code}"
                        variants.append(
                            OfferVariant(
                                key=key,
                                server=offer.name,
                                cpu_model=offer.cpu_model,
                                cores=offer.cores,
                                threads=offer.threads,
                                ram=ram,
                                disks=disks,
                                plan_code=plan_code,
                                configuration=fqn,
                                location=location,
                                availability=quantity["availability"],
                                price_ht=configuration_prices.get("ht"),
                                price_ttc=configuration_prices.get("ttc"),
                                page_url=offer.page_url,
                                cpu_frequency=offer.cpu_frequency,
                                installation_ht=(
                                    configuration_installation.get("ht")
                                    if configuration_installation
                                    else None
                                ),
                                installation_ttc=(
                                    configuration_installation.get("ttc")
                                    if configuration_installation
                                    else None
                                ),
                            )
                        )

        variants.sort(key=variant_price_sort_key)
        return variants, warnings
