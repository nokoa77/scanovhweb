from typing import Any

PRICE_SCALE = 100000000


def _monthly_price(item: dict[str, Any]) -> dict[str, float] | None:
    for pricing in item.get("pricings", []):
        if (
            pricing.get("mode") == "default"
            and pricing.get("phase") == 1
            and "renew" in pricing.get("capacities", [])
            and pricing.get("interval") == 1
            and pricing.get("intervalUnit") == "month"
        ):
            price = pricing.get("price")
            if price is None:
                return None
            tax = pricing.get("tax", 0) or 0
            return {
                "ht": round(price / PRICE_SCALE, 2),
                "ttc": round((price + tax) / PRICE_SCALE, 2),
            }
    return None


def _installation_price(item: dict[str, Any]) -> dict[str, float] | None:
    for pricing in item.get("pricings", []):
        if (
            pricing.get("mode") == "default"
            and pricing.get("phase") == 0
            and "installation" in pricing.get("capacities", [])
        ):
            price = pricing.get("price")
            if price is None:
                return None
            tax = pricing.get("tax", 0) or 0
            return {
                "ht": round(price / PRICE_SCALE, 2),
                "ttc": round((price + tax) / PRICE_SCALE, 2),
            }
    return None


class PricingCatalog:
    def __init__(self, data: dict[str, Any]):
        self.plan_prices: dict[str, dict[str, float]] = {}
        self.addon_prices: dict[str, dict[str, float]] = {}
        self.plan_addon_prices: dict[tuple[str, str], dict[str, float]] = {}
        self.plan_installation_prices: dict[str, dict[str, float]] = {}
        self.addon_installation_prices: dict[str, dict[str, float]] = {}
        self.plan_addon_installation_prices: dict[
            tuple[str, str], dict[str, float]
        ] = {}
        addon_items = {}

        for addon in data.get("addons", []):
            addon_code = addon.get("planCode")
            if not addon_code:
                continue
            addon_items[addon_code] = addon
            price = _monthly_price(addon)
            if price is not None:
                self.addon_prices[addon_code] = price
            installation_price = _installation_price(addon)
            if installation_price is not None:
                self.addon_installation_prices[addon_code] = installation_price

        for plan in data.get("plans", []):
            plan_code = plan.get("planCode")
            if not plan_code:
                continue
            price = _monthly_price(plan)
            if price is not None:
                self.plan_prices[plan_code] = price
            installation_price = _installation_price(plan)
            if installation_price is not None:
                self.plan_installation_prices[plan_code] = installation_price

            allowed_addon_codes = set()
            for family in plan.get("addonFamilies", []) or []:
                allowed_addon_codes.update(family.get("addons", []) or [])
            for addon_code in allowed_addon_codes:
                addon = addon_items.get(addon_code)
                product = addon.get("product") if addon else None
                if not product:
                    continue
                addon_price = self.addon_prices.get(addon_code)
                if addon_price is not None:
                    self.plan_addon_prices[(plan_code, product)] = addon_price
                addon_installation = self.addon_installation_prices.get(addon_code)
                if addon_installation is not None:
                    self.plan_addon_installation_prices[(plan_code, product)] = (
                        addon_installation
                    )

    def _calculate_fqn(
        self,
        fqn: str,
        plan_prices: dict[str, dict[str, float]],
        addon_prices: dict[str, dict[str, float]],
        plan_addon_prices: dict[tuple[str, str], dict[str, float]],
    ) -> dict[str, float] | None:
        parts = fqn.split(".")
        if not parts:
            return None
        plan_code = parts[0]
        plan_price = plan_prices.get(plan_code)
        if plan_price is None:
            return None

        price_ht = plan_price["ht"]
        price_ttc = plan_price["ttc"]
        for addon_name in parts[1:]:
            addon_price = plan_addon_prices.get((plan_code, addon_name))
            if addon_price is None:
                addon_price = addon_prices.get(addon_name) or addon_prices.get(
                    f"{addon_name}-{plan_code}"
                )
            if addon_price is not None:
                price_ht += addon_price["ht"]
                price_ttc += addon_price["ttc"]

        return {"ht": round(price_ht, 2), "ttc": round(price_ttc, 2)}

    def price_for_fqn(self, fqn: str) -> dict[str, float] | None:
        return self._calculate_fqn(
            fqn, self.plan_prices, self.addon_prices, self.plan_addon_prices
        )

    def installation_for_fqn(self, fqn: str) -> dict[str, float] | None:
        return self._calculate_fqn(
            fqn,
            self.plan_installation_prices,
            self.addon_installation_prices,
            self.plan_addon_installation_prices,
        )
