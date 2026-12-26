import html as html_module
import re

from .models import CatalogOffer

CARD_RE = re.compile(r'<div class="ods-card--all-server"[^>]*>')
PRICE_BLOCK_RE = re.compile(
    r'<div class="d-none" data-plancode=(?:"([^"]+)"|([^\s>]+))>'
)
TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r'href="?(https://eco\.ovhcloud\.com/fr/[^\s">]+)')
CPU_RE = re.compile(r"(\d+)\s*c\s*/\s*(\d+)\s*t", re.IGNORECASE)
FREQUENCY_RE = re.compile(
    r"(\d+(?:[,.]\d+)?)\s*GHz\s*/\s*(\d+(?:[,.]\d+)?)\s*GHz",
    re.IGNORECASE,
)


def _text(value: str) -> str:
    return " ".join(html_module.unescape(TAG_RE.sub(" ", value)).split())


def _price(value: str) -> float | None:
    normalized = html_module.unescape(value).replace("\xa0", " ")
    normalized = normalized.replace(" ", "").replace(",", ".")
    match = re.search(r"\d+(?:\.\d+)?", normalized)
    return float(match.group(0)) if match else None


def _section_prices(section: str) -> dict[str, float | None]:
    ht_match = re.search(r'<span class="price-value">\s*([^<]+)', section)
    ttc_match = re.search(r'<span class="price-vat">\s*soit\s*([^<]+)', section)
    price_ht = _price(ht_match.group(1)) if ht_match else None
    price_ttc = _price(ttc_match.group(1)) if ttc_match else None
    if price_ttc is None and price_ht is not None:
        price_ttc = round(price_ht * 1.2, 2)
    return {"ht": price_ht, "ttc": price_ttc}


def parse_catalog(document: str) -> list[CatalogOffer]:
    offers: list[CatalogOffer] = []
    cards = list(CARD_RE.finditer(document))

    for index, card_match in enumerate(cards):
        start = card_match.start()
        end = cards[index + 1].start() if index + 1 < len(cards) else len(document)
        block = document[start:end]
        opening_end = block.find(">")
        if opening_end < 0:
            continue
        opening = block[:opening_end]
        product_match = re.search(r'data-product-id="([^"]+)"', opening)
        if not product_match:
            continue
        product_id = product_match.group(1)

        text = _text(block)
        cpu_match = CPU_RE.search(text)
        frequency_match = FREQUENCY_RE.search(text)
        url_match = URL_RE.search(block)
        if not cpu_match or not url_match:
            continue

        product_parts = product_id.split("-|-", 1)
        name = product_parts[0]
        cpu_model = product_parts[1].replace("-", " ") if len(product_parts) > 1 else ""
        cpu_frequency = ""
        if frequency_match:
            cpu_frequency = f"{frequency_match.group(1)}-{frequency_match.group(2)}"
        plan_prices: dict[str, dict[str, float | None]] = {}
        price_blocks = list(PRICE_BLOCK_RE.finditer(block))
        cta_match = re.search(r'<div class="ods-card--all-server__cta"', block)

        for price_index, price_match in enumerate(price_blocks):
            plan_code = price_match.group(1) or price_match.group(2)
            if price_index + 1 < len(price_blocks):
                section_end = price_blocks[price_index + 1].start()
            elif cta_match:
                section_end = cta_match.start()
            else:
                section_end = len(block)
            section = block[price_match.end():section_end]
            plan_prices[plan_code] = _section_prices(section)

        if not plan_prices:
            for plan_match in re.finditer(
                r'data-product-id="([^"]+)"[^>]*data-product-plancode=', block
            ):
                plan_code = plan_match.group(1)
                if "|-" not in plan_code:
                    plan_prices[plan_code] = _section_prices(block)

        offers.append(
            CatalogOffer(
                id=product_id,
                name=name,
                cpu_model=cpu_model,
                cores=int(cpu_match.group(1)),
                threads=int(cpu_match.group(2)),
                page_url=html_module.unescape(url_match.group(1)),
                plan_prices=plan_prices,
                cpu_frequency=cpu_frequency,
            )
        )

    return offers
