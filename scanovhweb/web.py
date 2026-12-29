import base64
import binascii
import html
import hmac
import json
import logging
import secrets
import time
import uuid
from datetime import datetime
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs

from .criteria import optional_float
from .disks import normalize_disk_types
from .llm import LLMClient
from .manager import ScanManager
from .models import (
    EmailSettings,
    Filters,
    ReferenceConfig,
    ScanSchedule,
    variant_price_sort_key,
)
from .notifier import EmailNotifier
from .storage import StateStore
from .timezone import get_timezone

logger = logging.getLogger(__name__)

PAGE_CSS = """
:root{--ink:#17233c;--muted:#667085;--primary:#5b5bd6;--primary-dark:#4343a6;--accent:#0e9f8a;--accent-soft:#e6f7f3;--danger:#c4320a;--warning:#8a5a00;--bg:#f4f6fb;--card:#fff;--line:#e4e7ec;--soft:#f8f9fc}
*{box-sizing:border-box}body{font-family:Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:0;background:var(--bg);color:var(--ink);line-height:1.5}main{max-width:1400px;margin:auto;padding:1.5rem}a{color:var(--primary);text-decoration:none}a:hover{text-decoration:underline}.app-header{display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;margin-bottom:1.25rem}.eyebrow{text-transform:uppercase;letter-spacing:.08em;font-size:.75rem;font-weight:700;color:var(--primary);margin:0 0 .25rem}h1{font-size:clamp(1.7rem,4vw,2.5rem);line-height:1.1;margin:.2rem 0 .5rem;color:var(--ink)}h2{font-size:1.15rem;margin:0 0 .75rem}.header-meta,.muted,small,.help{color:var(--muted)}.status-pill{display:inline-flex;align-items:center;gap:.4rem;background:var(--accent-soft);color:#087b6c;padding:.4rem .7rem;border-radius:999px;font-size:.8rem;font-weight:700;white-space:nowrap}.status-pill::before{content:"";width:.5rem;height:.5rem;border-radius:50%;background:var(--accent)}.top-nav{display:flex;gap:.5rem;flex-wrap:wrap;margin:0 0 1rem}.top-nav a{padding:.45rem .75rem;border:1px solid var(--line);border-radius:.6rem;background:white;font-weight:600}.card{background:var(--card);padding:1.25rem;margin:1rem 0;border:1px solid var(--line);border-radius:1rem;box-shadow:0 4px 16px #17233c08}.card-header{display:flex;justify-content:space-between;gap:1rem;align-items:flex-start}.card-header p{margin:.2rem 0 0}.hero{background:linear-gradient(135deg,#17233c,#343a78);color:white;border:0}.hero h2,.hero p{color:white}.hero .muted{color:#d9def5}.hero .status-pill{background:#ffffff20;color:white}.hero .status-pill::before{background:#6ee7d0}.hero button{background:white;color:var(--ink);border-color:white}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:.8rem}.settings-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:1rem}.settings-grid .card{margin:0}.settings-wide{grid-column:1/-1}.preference-note{background:#eef0ff;border-radius:.65rem;padding:.7rem}.filter-note{background:#fff4cc;border-radius:.65rem;padding:.7rem}label{display:block;font-size:.88rem;font-weight:600}input,select,textarea{width:100%;padding:.65rem .7rem;margin-top:.3rem;border:1px solid #cfd4df;border-radius:.55rem;background:white;color:var(--ink);font:inherit}input:focus,select:focus,textarea:focus{outline:3px solid #5b5bd622;border-color:var(--primary)}.check{display:flex;align-items:center;gap:.55rem;font-weight:600}.check input{width:auto;margin:0;accent-color:var(--primary)}button,.button{display:inline-block;padding:.65rem 1rem;margin-top:.8rem;cursor:pointer;background:var(--primary);color:white;border:1px solid var(--primary);border-radius:.6rem;font-weight:700}button:hover{background:var(--primary-dark)}button.secondary{background:white;color:var(--primary)}button:disabled{opacity:.55;cursor:not-allowed}.help{font-size:.82rem;margin:.65rem 0}.error{color:var(--danger);background:#fff1f0;padding:.75rem;border-radius:.6rem}.warning{color:var(--warning)}small{color:var(--muted)}.badge{display:inline-block;padding:.15rem .45rem;border-radius:.4rem;background:#eef0ff;color:var(--primary);font-size:.75rem;font-weight:700}.badge.new{background:#fff4cc;color:#8a5a00}.iso{background:#f0fdf9;border-color:#b7e7dc}.schedule-summary{display:flex;gap:.5rem;flex-wrap:wrap;margin:.5rem 0}.schedule-summary span{background:var(--soft);border:1px solid var(--line);padding:.35rem .55rem;border-radius:.5rem;font-size:.85rem}.hero .schedule-summary span{background:#ffffff12;border-color:#ffffff30;color:white}.table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:.75rem}table{border-collapse:collapse;width:100%;background:white}th,td{padding:.7rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{background:#eef0ff;color:var(--ink);font-size:.8rem}tr.new{background:#fff9e6}tbody tr:last-child td{border-bottom:0}@media(max-width:700px){main{padding:1rem}.app-header{display:block}.status-pill{margin-top:.75rem}.card{padding:1rem;border-radius:.8rem}.settings-grid{grid-template-columns:1fr}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.table-wrap{border:0;overflow:visible}table,tbody,tr,td{display:block;width:100%}thead{display:none}tr{margin-bottom:1rem;border:1px solid var(--line);border-radius:.75rem;overflow:hidden;background:white}td{display:flex;justify-content:space-between;gap:1rem;padding:.55rem .7rem;border-bottom:1px solid var(--line)}td:last-child{border-bottom:0}td::before{content:attr(data-label);font-weight:700;color:var(--muted);flex:0 0 42%}td>*{min-width:0}th,td{font-size:.9rem}.top-nav a{flex:1;text-align:center}}
"""

PAGE_CSS += """
.screen{display:none}.screen.active{display:block}.bottom-nav{display:none}.kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.75rem;margin:1rem 0}.kpi{background:var(--card);border:1px solid var(--line);border-radius:.9rem;padding:1rem;text-align:center}.kpi strong{display:block;font-size:clamp(1.1rem,3vw,1.65rem);color:var(--primary)}.kpi span{display:block;color:var(--muted);font-size:.8rem;margin-top:.2rem}.best-offer{background:var(--accent-soft);border:1px solid #b7e7dc;border-radius:1rem;padding:1.1rem;margin:1rem 0}.best-offer h3{margin:.2rem 0}.best-offer .offer-price{color:var(--ink)}.home-highlights .button{margin-top:.5rem}.offer-card{background:var(--card);border:1px solid var(--line);border-radius:1rem;padding:1rem;box-shadow:0 3px 12px #17233c08}.offer-card.new{border-color:#e7c66a}.offer-card-top{display:flex;justify-content:space-between;gap:.75rem;align-items:flex-start}.offer-card h3{margin:0;font-size:1.05rem}.offer-card p{margin:.25rem 0}.offer-price{text-align:right;flex:none}.offer-price strong{display:block;font-size:1.25rem;color:var(--primary)}.offer-price small{display:block}.offer-chips{display:flex;flex-wrap:wrap;gap:.35rem;margin:.75rem 0}.offer-chips span{background:var(--soft);border:1px solid var(--line);border-radius:999px;padding:.25rem .5rem;font-size:.78rem}.offer-meta{font-size:.85rem;color:var(--muted)}.offer-meta strong{color:var(--ink)}.offer-details{margin-top:.65rem}.offer-details summary{cursor:pointer;color:var(--primary);font-weight:700}.offer-detail-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.5rem;margin:.8rem 0}.offer-detail-grid p{background:var(--soft);border-radius:.55rem;padding:.55rem;margin:0}.offer-detail-grid span{display:block;color:var(--muted);font-size:.75rem}.offer-detail-grid strong{display:block;font-size:.88rem}.llm-note{background:#eef0ff;border-radius:.65rem;padding:.7rem;font-size:.88rem}.mobile-offers{display:none}.desktop-table{display:block}.badge.good{background:var(--accent-soft);color:#087b6c}.badge.bad{background:#fff1f0;color:var(--danger)}.tab-count{display:inline-flex;align-items:center;justify-content:center;min-width:1.1rem;height:1.1rem;padding:0 .25rem;border-radius:999px;background:var(--danger);color:white;font-size:.68rem}.bottom-nav a.active{color:var(--primary)}.top-nav a.active{border-color:var(--primary);color:var(--primary)}
@media(max-width:700px){main{padding-bottom:6rem}.top-nav{display:none}.bottom-nav{display:flex;position:fixed;z-index:50;left:0;right:0;bottom:0;background:#12151d;border-top:1px solid #2a3042;padding:.55rem .35rem calc(.55rem + env(safe-area-inset-bottom));box-shadow:0 -5px 20px #17233c20}.bottom-nav a{flex:1;display:flex;flex-direction:column;align-items:center;gap:.15rem;color:#aab2c5;font-size:.72rem;font-weight:700;text-decoration:none;position:relative;padding:.2rem}.bottom-nav a .tab-icon{font-size:1.1rem;line-height:1}.bottom-nav a.active{color:#aab7ff}.bottom-nav .tab-count{position:absolute;top:-.35rem;right:18%}.desktop-table{display:none}.mobile-offers{display:grid;gap:.75rem}.kpis{gap:.45rem}.kpi{padding:.75rem .35rem}.kpi strong{font-size:1.05rem}.offer-card-top{display:block}.offer-price{text-align:left;margin-top:.55rem}.offer-price strong{display:inline;font-size:1.35rem}.offer-price small{display:inline;margin-left:.3rem}.offer-detail-grid{grid-template-columns:1fr}.app-header .status-pill{white-space:normal}}
"""
PAGE_CSS += """
.login-main{max-width:520px;margin:10vh auto;padding:1rem}.login-card{margin:0}.login-card input{font-size:1rem}.filter-list{list-style:none;padding:0;margin:.75rem 0}.filter-list li{display:flex;justify-content:space-between;align-items:center;gap:.75rem;padding:.55rem 0;border-bottom:1px solid var(--line)}.filter-list li:last-child{border-bottom:0}.filter-list form{margin:0;flex:none}.filter-list button{margin:0;padding:.4rem .65rem}fieldset{border:1px solid var(--line);border-radius:.75rem;padding:.85rem;margin:0 0 1rem}legend{font-weight:700;padding:0 .35rem}.nav-icon{margin-right:.35rem}.top-nav a.nav-logout{color:var(--danger);border-color:#e5b1a8}.top-nav a.nav-logout:hover{background:#fff1f0}.bottom-nav a.nav-logout{color:#ff8a80}@media(max-width:700px){.bottom-nav{overflow-x:auto}.bottom-nav a{min-width:4.5rem}}
"""
PAGE_CSS += """
.app-footer{margin-top:1.5rem;padding:1rem 0;text-align:center;color:var(--muted);font-size:.9rem}.app-footer p{margin:0}.app-footer a{font-weight:700}
"""


def _escape(value) -> str:
    return html.escape(str(value), quote=True)


def _price(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.2f} €".replace(".", ",")


def _best_price(variants: list[dict]) -> float | None:
    prices = [
        variant.get("price_ttc")
        for variant in variants
        if variant.get("price_ttc") is not None
    ]
    return min(prices) if prices else None


def _latest_full_scan_index(history: list[dict]) -> int | None:
    for index in range(len(history) - 1, -1, -1):
        if not history[index].get("identical"):
            return index
    return None


def _cpu_speeds(value: str) -> tuple[str, str]:
    if not value:
        return "—", "—"
    parts = value.split("-", 1)
    base = parts[0].strip() or "—"
    maximum = parts[1].strip() if len(parts) > 1 else "—"
    return base, maximum or "—"


def _format_ghz(value: str) -> str:
    return f"{value} GHz" if value and value != "—" else "—"


def _availability_label(value: str) -> str:
    normalized = (value or "").lower()
    if normalized == "available":
        return "Disponible"
    if normalized in {"1h-low", "1h-high"}:
        return "Disponible instantanément"
    if normalized.endswith("h") or "-low" in normalized or "-high" in normalized:
        hours = normalized.split("h", 1)[0]
        if hours.isdigit():
            return f"Livraison sous {hours} h"
    return value


def _format_scan_date(value: str) -> str:
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value)
        timezone = get_timezone()
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone)
        else:
            parsed = parsed.astimezone(timezone)
        return parsed.strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(value)


def _source(report: dict) -> str:
    return "automatique" if report.get("auto") else "manuel"


def _filter_summary(filter: Filters) -> str:
    parts = []
    if filter.countries:
        parts.append("pays " + "/".join(filter.countries))
    if filter.cores is not None or filter.threads is not None:
        parts.append(f"{filter.cores or '—'} c / {filter.threads or '—'} t")
    if filter.min_cpu_frequency_ghz is not None or filter.max_cpu_frequency_ghz is not None:
        minimum = filter.min_cpu_frequency_ghz
        maximum = filter.max_cpu_frequency_ghz
        parts.append(
            f"CPU {minimum if minimum is not None else '—'}–{maximum if maximum is not None else '—'} GHz"
        )
    if filter.min_ram_gb is not None or filter.max_ram_gb is not None:
        minimum = filter.min_ram_gb
        maximum = filter.max_ram_gb
        parts.append(
            f"RAM {minimum if minimum is not None else '—'}–{maximum if maximum is not None else '—'} Go"
        )
    if filter.max_installation_ttc is not None:
        parts.append(f"installation ≤ {filter.max_installation_ttc:g} € TTC")
    if filter.max_recurring_price_ttc is not None:
        parts.append(f"loyer ≤ {filter.max_recurring_price_ttc:g} € TTC/mois")
    if filter.max_price_ttc is not None:
        parts.append(f"prix de base ≤ {filter.max_price_ttc:g} € TTC")
    if filter.disk_types:
        parts.append("disques " + "/".join(filter.disk_types))
    if filter.exclude_disk_types:
        parts.append("hors " + "/".join(filter.exclude_disk_types))
    return " · ".join(parts) if parts else "Tous les serveurs"


def _filter_label(filter: Filters, custom_filters: list[Filters]) -> str:
    if filter.id == "france_8_16":
        return "défaut1 — France + 8c/16t"
    if filter.id == "france_all":
        return "défaut2 — Tous les serveurs France"
    for index, custom_filter in enumerate(custom_filters, start=1):
        if custom_filter.id == filter.id:
            return f"perso{index} — {filter.name}"
    return filter.name


def _selected(condition: bool) -> str:
    return "selected" if condition else ""


def _form_boolean(form: dict[str, list[str]], key: str, default: bool) -> bool:
    values = form.get(key)
    if not values:
        return default
    return values[0].strip().lower() in {"1", "true", "yes", "on"}


def _format_schedule(start_hour: int, end_hour: int, interval_hours: int, minute: int) -> str:
    frequency = (
        "Toutes les heures"
        if interval_hours == 1
        else f"Toutes les {interval_hours} heures"
    )
    return (
        f"{frequency}, de {start_hour:02d}h à {end_hour:02d}h, "
        f"à {minute:02d} min"
    )


def _schedule_description(schedule: ScanSchedule) -> str:
    parts = []
    if schedule.enabled:
        parts.append(
            _format_schedule(
                schedule.start_hour,
                schedule.end_hour,
                schedule.interval_hours,
                schedule.minute,
            )
        )
    if schedule.second_enabled:
        parts.append(
            "2e passage : "
            + _format_schedule(
                schedule.second_start_hour,
                schedule.second_end_hour,
                schedule.second_interval_hours,
                schedule.second_minute,
            )
        )
    return " | ".join(parts) if parts else "Scans automatiques désactivés"


def _installation_label(variant: dict) -> str:
    ht = variant.get("installation_ht")
    ttc = variant.get("installation_ttc")
    if ht is None and ttc is None:
        return "—"
    labels = []
    if ht is not None:
        labels.append(f"{_price(ht)} HT")
    if ttc is not None:
        labels.append(f"{_price(ttc)} TTC")
    return " · ".join(labels)


def _difference_label(price_ttc: float | None, reference: ReferenceConfig) -> str:
    if price_ttc is None:
        return "—"
    delta = price_ttc - reference.price_ttc
    return f"{delta:+.2f} €".replace(".", ",")


def _render_variant_card(
    variant: dict, reference: ReferenceConfig, new_keys: set[str]
) -> str:
    key = variant.get("key", "")
    is_new = key in new_keys
    new_badge = ' <span class="badge new">Nouvelle</span>' if is_new else ""
    card_class = "offer-card new" if is_new else "offer-card"
    cpu_base, cpu_max = _cpu_speeds(variant.get("cpu_frequency", ""))
    price_ttc = variant.get("price_ttc")
    difference = _difference_label(price_ttc, reference)
    installation = _installation_label(variant)
    availability = _escape(_availability_label(variant.get("availability", "")))
    return f"""<article class="{card_class}">
<div class="offer-card-top"><div><h3>{_escape(variant.get('server', ''))}{new_badge}</h3><p class="muted">{_escape(variant.get('plan_code', ''))} · {_escape(variant.get('location', ''))}</p></div><div class="offer-price"><strong>{_price(price_ttc)}</strong><small>TTC/mois</small></div></div>
<div class="offer-chips"><span>{_escape(variant.get('cores', ''))} c / {_escape(variant.get('threads', ''))} t</span><span>{_escape(variant.get('ram', ''))}</span><span>{_escape(variant.get('disks', ''))}</span><span>{availability}</span></div>
<p class="offer-meta"><strong>Installation :</strong> {_escape(installation)}<br><strong>Écart référence :</strong> {_escape(difference)}</p>
<details class="offer-details"><summary>Voir la fiche complète</summary>
<div class="offer-detail-grid">
<p><span>CPU</span><strong>{_escape(variant.get('cpu_model', ''))}</strong></p>
<p><span>Fréquences</span><strong>{_escape(_format_ghz(cpu_base))} / {_escape(_format_ghz(cpu_max))}</strong></p>
<p><span>Prix HT</span><strong>{_price(variant.get('price_ht'))}</strong></p>
<p><span>Disponibilité</span><strong>{availability}</strong></p>
<p><span>Configuration</span><strong>{_escape(variant.get('configuration', ''))}</strong></p>
</div>
<p class="llm-note"><strong>Analyse LLM :</strong> {_escape(variant.get('llm_analysis') or '—')}</p>
<a class="button" href="{_escape(variant.get('page_url', ''))}" target="_blank" rel="noopener">Ouvrir chez OVH</a>
</details></article>"""


def _render_home_highlights(
    report: dict | None,
    reference: ReferenceConfig,
    latest_full_index: int | None = None,
) -> str:
    variants = sorted(
        (report or {}).get("variants", []), key=variant_price_sort_key
    )
    best = next(
        (variant for variant in variants if variant.get("price_ttc") is not None),
        None,
    )
    best_price = _price(best.get("price_ttc")) if best else "—"
    best_difference = (
        _difference_label(best.get("price_ttc"), reference) if best else "—"
    )
    kpis = f"""<div class="kpis">
<div class="kpi"><strong>{len(variants)}</strong><span>offres disponibles</span></div>
<div class="kpi"><strong>{best_price}</strong><span>meilleur prix TTC</span></div>
<div class="kpi"><strong>{_escape(best_difference)}</strong><span>écart vs référence</span></div>
</div>"""
    if best:
        best_url = _escape(best.get('page_url', ''))
        best_card = f"""<article class="best-offer">
<p class="eyebrow">Meilleure affaire</p><h3><a href="{best_url}" target="_blank" rel="noopener">{_escape(best.get('server', ''))}</a></h3>
<p>{_escape(best.get('cores', ''))} c / {_escape(best.get('threads', ''))} t · {_escape(best.get('ram', ''))} · {_escape(best.get('disks', ''))}</p>
<div class="offer-price"><strong>{best_price}</strong><small>TTC/mois</small></div>
<p class="offer-meta">Installation : {_escape(_installation_label(best))}<br>Écart référence : {_escape(best_difference)}</p>
<a class="button" href="{best_url}" target="_blank" rel="noopener">Ouvrir la meilleure offre chez OVH</a>
<a class="button secondary" href="/resultats">Voir les offres triées</a>
</article>"""
    else:
        message = (
            "Les prix ne sont pas encore disponibles."
            if variants
            else "Lancez un scan pour découvrir les meilleures affaires."
        )
        best_card = f"""<article class="best-offer"><h3>Pas de meilleure affaire à afficher</h3><p>{message}</p></article>"""
    full_results_link = ""
    if report and report.get("identical") and latest_full_index is not None:
        full_results_link = (
            f'<p><a href="/scans/{latest_full_index}">Voir les derniers résultats complets</a></p>'
        )
    scan_used = (
        f'<p class="scan-used">Scan utilisé : <strong>{_escape(_format_scan_date(report.get("scanned_at", "")))}</strong> · {_source(report)}'
        + (" · ISO" if report.get("identical") else "")
        + "</p>"
        if report
        else '<p class="scan-used">Scan utilisé : aucun scan</p>'
    )
    return f'<div class="home-highlights">{scan_used}{kpis}{best_card}{full_results_link}</div>'


def _navigation_links() -> list[tuple[str, str, str, str]]:
    return [
        ("/", "accueil", "⌂", "Accueil"),
        ("/resultats", "resultats", "▦", "Résultats"),
        ("/reglages#planification", "planification", "◷", "Planification"),
        ("/reglages", "reglages", "⚙", "Réglages"),
        ("/archives", "archives", "▤", "Archives"),
        ("/logout", "logout", "↪", "Déconnexion"),
    ]


def _top_nav(active: str = "") -> str:
    parts = []
    for href, key, icon, label in _navigation_links():
        classes = []
        if active == key:
            classes.append("active")
        if key == "logout":
            classes.append("nav-logout")
        class_attr = f' class="{" ".join(classes)}"' if classes else ""
        aria = ' aria-current="page"' if active == key else ""
        parts.append(
            f'<a href="{href}"{class_attr}{aria}><span class="nav-icon" aria-hidden="true">{icon}</span>{label}</a>'
        )
    return f'<nav class="top-nav" aria-label="Navigation">' + "".join(parts) + "</nav>"


def _bottom_nav(active: str = "", variant_count: int = 0) -> str:
    parts = []
    for href, key, icon, label in _navigation_links():
        is_active = active == key
        class_name = "tab active" if is_active else "tab"
        if key == "logout":
            class_name += " nav-logout"
        aria = ' aria-current="page"' if is_active else ""
        badge = ""
        if key == "resultats" and variant_count:
            badge = f'<span class="tab-count">{variant_count}</span>'
        parts.append(
            f'<a href="{href}" class="{class_name}"{aria}><span class="tab-icon" aria-hidden="true">{icon}</span><span>{label}</span>{badge}</a>'
        )
    return '<nav class="bottom-nav" aria-label="Navigation mobile">' + "".join(parts) + "</nav>"


def credentials_valid(header: str, username: str, password: str) -> bool:
    if not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode("utf-8")
        provided_username, provided_password = decoded.split(":", 1)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    return hmac.compare_digest(provided_username, username) and hmac.compare_digest(
        provided_password, password
    )


def _render_report(report: dict, reference: ReferenceConfig, index: int, force_full: bool = False) -> str:
    if report.get("identical") and not force_full:
        variants = report.get("variants", [])
        return f"""<section class="card iso">
<p><strong>ISO</strong> — {len(variants)} réponse(s) · meilleure offre : {_price(_best_price(variants))} TTC/mois. <a href="/scans/{index}">Voir le détail</a></p>
</section>"""

    variants = sorted(report.get("variants", []), key=variant_price_sort_key)
    new_keys = set(report.get("new_keys", []))
    parts = [
        f"""<section class="card">
<h2>Résultats — {_escape(_format_scan_date(report.get('scanned_at', '')))} ({_source(report)})</h2>
<p>{len(variants)} variante(s) commandable(s).</p>
"""
    ]

    if variants:
        mobile_cards = []
        parts.append(
            """<p class="help">Offres triées par prix récurrent TTC croissant.</p><div class="table-wrap desktop-table"><table><thead><tr>
<th>Serveur</th><th>CPU</th><th>CPU base</th><th>CPU max</th><th>RAM</th><th>Disques</th><th>Ville</th>
<th>Disponibilité</th><th>Prix TTC</th><th>Frais installation</th><th>Écart référence</th><th>Analyse LLM</th><th>Lien</th>
</tr></thead><tbody>"""
        )
        for variant in variants:
            key = variant.get("key", "")
            row_class = ' class="new"' if key in new_keys else ""
            new_badge = ' <span class="badge new">Nouvelle</span>' if key in new_keys else ""
            cpu_base, cpu_max = _cpu_speeds(variant.get("cpu_frequency", ""))
            price_ttc = variant.get("price_ttc")
            difference = "—"
            if price_ttc is not None:
                delta = price_ttc - reference.price_ttc
                difference = f"{delta:+.2f} €".replace(".", ",")
            parts.append(
                f"""<tr{row_class}>
<td data-label="Serveur">{_escape(variant.get('server', ''))}{new_badge}<br><small>{_escape(variant.get('plan_code', ''))}</small></td>
<td data-label="CPU">{_escape(variant.get('cpu_model', ''))}<br><small>{variant.get('cores', '')} c / {variant.get('threads', '')} t</small></td>
<td data-label="CPU base">{_escape(_format_ghz(cpu_base))}</td>
<td data-label="CPU max">{_escape(_format_ghz(cpu_max))}</td>
<td data-label="RAM">{_escape(variant.get('ram', ''))}</td>
<td data-label="Disques">{_escape(variant.get('disks', ''))}</td>
<td data-label="Ville">{_escape(variant.get('location', ''))}</td>
<td data-label="Disponibilité">{_escape(_availability_label(variant.get('availability', '')))}</td>
<td data-label="Prix TTC">{_price(price_ttc)}</td>
<td data-label="Frais installation">{_escape(_installation_label(variant))}</td>
<td data-label="Écart référence">{difference}</td>
<td data-label="Analyse LLM">{_escape(variant.get('llm_analysis') or '—')}</td>
<td data-label="Lien"><a href="{_escape(variant.get('page_url', ''))}" target="_blank" rel="noopener">Ouvrir</a></td>
</tr>"""
            )
            mobile_cards.append(_render_variant_card(variant, reference, new_keys))
        parts.append("</tbody></table></div>")
        parts.append('<div class="mobile-offers">' + "".join(mobile_cards) + "</div>")
    else:
        parts.append("<p>Aucune variante commandable.</p>")

    warnings = report.get("warnings", [])
    if warnings:
        parts.append('<p class="warning">Avertissements :</p><ul>')
        for warning in warnings:
            parts.append(f"<li>{_escape(warning)}</li>")
        parts.append("</ul>")
    parts.append("</section>")
    return "".join(parts)


def _kofi_footer() -> str:
    return (
        '<footer class="app-footer"><p>Tu aimes scanovhweb ? '
        '<a href="https://ko-fi.com/nokoa77" target="_blank" rel="noopener">'
        'Offre-moi un café sur Ko-fi ☕</a> pour m’encourager à continuer !</p></footer>'
    )


def _page(title: str, content: str, active: str = "", variant_count: int = 0) -> str:
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(title)}</title><style>{PAGE_CSS}</style></head>
<body><main><header class="app-header"><div><p class="eyebrow">Pilotage local</p><h1>scanovhweb</h1><p class="muted">Disponibilités et prix des serveurs OVHcloud, au même endroit.</p></div><span class="status-pill">Loopback</span></header>{_top_nav(active)}<h2>{_escape(title)}</h2>{content}{_bottom_nav(active, variant_count)}{_kofi_footer()}</main></body></html>"""


def render_login(error: str = "") -> str:
    error_html = f'<p class="error">{_escape(error)}</p>' if error else ""
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Connexion — scanovhweb</title><style>{PAGE_CSS}</style></head>
<body><main class="login-main"><section class="card login-card"><p class="eyebrow">scanovhweb</p><h1>Connexion</h1>
<p class="muted">Saisissez le mot de passe de l’application locale.</p>{error_html}
<form method="post" action="/login">
<label for="password">Mot de passe</label>
<input id="password" type="password" name="password" autocomplete="current-password" required autofocus>
<button type="submit">Se connecter</button>
</form></section>{_kofi_footer()}</main></body></html>"""


def render_archives(store: StateStore) -> str:
    history = store.scan_history()
    rows = []
    for index, report in reversed(list(enumerate(history))):
        rows.append(
            f"""<tr><td data-label="#">{index + 1}</td><td data-label="Date">{_escape(_format_scan_date(report.get('scanned_at', '')))}</td>
<td data-label="Type">{_source(report)}</td><td data-label="Variantes">{len(report.get('variants', []))}</td>
<td data-label="Meilleure offre">{_price(_best_price(report.get('variants', [])))}</td>
<td data-label="ISO">{'ISO' if report.get('identical') else ''}</td><td data-label="Détail"><a href="/scans/{index}">Détail</a></td></tr>"""
        )
    content = f"""<p><a href="/">Retour à l’accueil</a></p>
<div class="table-wrap"><table><thead><tr><th>#</th><th>Date</th><th>Type</th><th>Variantes</th><th>Meilleure offre</th><th>ISO</th><th>Détail</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>"""
    variant_count = len(history[-1].get("variants", [])) if history else 0
    return _page("Archives des scans", content, active="archives", variant_count=variant_count)


def render_scan_detail(store: StateStore, index: int) -> str:
    history = store.scan_history()
    if index < 0 or index >= len(history):
        raise IndexError(index)
    content = f"""<p><a href="/">Retour à l’accueil</a> · <a href="/archives">Archives des scans</a></p>
{_render_report(history[index], store.reference(), index, force_full=True)}"""
    variant_count = len(history[index].get("variants", []))
    return _page("Détail du scan", content, active="resultats", variant_count=variant_count)


def render_dashboard(store: StateStore, manager: ScanManager, notifier: EmailNotifier, llm: LLMClient | None = None, active: str = "accueil") -> str:
    reference = store.reference()
    error = store.last_error()
    last_auto_scan = store.last_auto_scan()
    last_auto_scan_second = store.last_auto_scan_second()
    progress = store.scan_progress()
    history = store.scan_history()
    latest_report = history[-1] if history else store.report()
    variant_count = len((latest_report or {}).get("variants", []))
    active_filter = store.active_filter()
    custom_filters = store.custom_filters()
    active_filter_label = _filter_label(active_filter, custom_filters)
    schedule = store.scan_schedule()
    timezone = get_timezone()
    schedule_text = _schedule_description(schedule)
    schedule_checked = "checked" if schedule.enabled else ""
    second_schedule_checked = "checked" if schedule.second_enabled else ""
    email_settings = store.email_settings()
    email_enabled = notifier.enabled
    email_to = getattr(notifier, "to_address", "")
    email_auto = email_settings.auto_enabled
    email_manual = email_settings.manual_enabled
    latest_full_index = _latest_full_scan_index(history)
    latest_index = len(history) - 1 if history else 0

    if manager.scanning:
        status = f"Scan en cours… {_escape(progress or '')}"
    else:
        status = "Prêt"
    disabled = "disabled" if manager.scanning else ""
    home_class = "screen screen-accueil" + (" active" if active == "accueil" else "")
    results_class = "screen screen-resultats" + (" active" if active == "resultats" else "")
    settings_class = "screen screen-reglages" + (" active" if active == "reglages" else "")

    parts = [
        f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>scanovhweb</title>
<style>{PAGE_CSS}</style>
</head>
<body><main>
<header class="app-header"><div><p class="eyebrow">Pilotage local</p><h1>scanovhweb</h1><p class="muted">Disponibilités et prix des serveurs OVHcloud, au même endroit.</p></div><span class="status-pill">Loopback</span></header>
{_top_nav(active)}
"""
    ]

    if error:
        parts.append(f'<p class="error">Erreur : {_escape(error)}</p>')

    parts.append(f'<section class="{home_class}">')
    parts.append(
        f"""<section class="card hero">
<div class="card-header"><div><p class="eyebrow">Surveillance OVH</p><h2>Contrôle des scans</h2><p class="muted">Lance un scan ou consulte les dernières disponibilités.</p></div><span class="status-pill">Local</span></div>
<div class="schedule-summary"><span>{_escape(schedule_text)}</span><span>fuseau {_escape(timezone.key)}</span></div>
<p class="muted">Filtre activé : <strong>{_escape(active_filter_label)}</strong> · {_escape(_filter_summary(active_filter))}</p>
<form method="post" action="/scan"><button type="submit" {disabled}>Lancer un scan maintenant</button></form>
<p id="scan-progress" aria-live="polite">{status}</p>
<p class="muted">Notifications email : {'activées' if notifier.enabled else 'désactivées'}.
{'SMTP incomplet.' if notifier.enabled and not notifier.configured else ''}<br>
Dernier scan automatique : {_escape(_format_scan_date(last_auto_scan) if last_auto_scan else 'jamais')}<br>
Second passage : {_escape(_format_scan_date(last_auto_scan_second) if last_auto_scan_second else 'jamais')}</p>
</section>"""
    )
    parts.append(_render_home_highlights(latest_report, reference, latest_full_index))
    parts.append("</section>")
    default_filters = [
        ("france_8_16", "défaut1", "France + 8c/16t"),
        ("france_all", "défaut2", "Tous les serveurs France"),
    ]
    options = [
        f'<option value="{filter_id}" {_selected(active_filter.id == filter_id)}>{label} — {_escape(name)}</option>'
        for filter_id, label, name in default_filters
    ]
    filter_labels = {filter_id: f"{label} — {name}" for filter_id, label, name in default_filters}
    for custom_index, custom_filter in enumerate(custom_filters, start=1):
        label = f"perso{custom_index}"
        filter_labels[custom_filter.id] = f"{label} — {custom_filter.name}"
        options.append(
            f'<option value="{_escape(custom_filter.id)}" {_selected(active_filter.id == custom_filter.id)}>{label} — {_escape(custom_filter.name)}</option>'
        )
    active_filter_label = filter_labels.get(active_filter.id, active_filter.name)
    custom_filter_items = "".join(
        f'<li><span>perso{index} — {_escape(custom_filter.name)}</span>'
        f'<form method="post" action="/filters/delete">'
        f'<input type="hidden" name="filter_id" value="{_escape(custom_filter.id)}">'
        '<button type="submit" class="secondary">Supprimer</button></form></li>'
        for index, custom_filter in enumerate(custom_filters, start=1)
    )
    llm_status = "activé" if llm and llm.enabled else "désactivé"

    parts.append(f'<section class="{settings_class}">')
    parts.append('<div class="settings-grid">')
    parts.append(
        f"""<section class="card">
<p class="eyebrow">Configuration</p><h2>Serveur de référence et préférences</h2>
<form method="post" action="/reference">
<div class="grid">
<label>Cœurs <input type="number" name="cores" value="{reference.cores}" required></label>
<label>Threads <input type="number" name="threads" value="{reference.threads}" required></label>
<label>RAM (Go) <input type="number" name="ram_gb" value="{reference.ram_gb}" required></label>
<label>Disques <input name="disks" value="{_escape(reference.disks)}" required></label>
<label>Fréquence CPU <input name="cpu_frequency" value="{_escape(reference.cpu_frequency)}" required></label>
<label>Modèle CPU <input name="cpu_model" value="{_escape(reference.cpu_model)}" required></label>
<label>Loyer récurrent TTC (€) <input type="number" name="price_ttc" min="0" step="0.01" value="{reference.price_ttc}" required></label>
<label>Installation HT (€) <input type="number" name="installation_ht" min="0" step="0.01" value="{'' if reference.installation_ht is None else reference.installation_ht}"></label>
<label>Installation TTC (€) <input type="number" name="installation_ttc" min="0" step="0.01" value="{'' if reference.installation_ttc is None else reference.installation_ttc}"></label>
</div>
<fieldset>
<legend>Préférences de serveur — souhait indicatif</legend>
<label for="server-preferences">Serveur idéal que tu aimerais louer</label>
<textarea id="server-preferences" name="server_preferences" rows="5" placeholder="Ex. : je privilégie un CPU d’au moins 4 GHz, 64 Go de RAM, un loyer proche ou inférieur à la référence et des frais d’installation limités.">{_escape(reference.server_preferences)}</textarea>
<p class="help preference-note"><strong>Indicatif, non éliminatoire :</strong> décris en langage naturel tes souhaits de CPU, de frais d’installation, de loyer récurrent et de RAM, avec ou sans comparaison au serveur de référence. Ce texte sert uniquement au LLM pour estimer si les offres correspondent peu, moyennement ou beaucoup à ton souhait ; il ne supprime aucune offre.</p>
</fieldset>
<button type="submit">Enregistrer la référence et les préférences</button>
</form>
</section>"""
    )
    parts.append(
        f"""<section class="card">
<p class="eyebrow">Configuration</p><h2>Filtres d’offres — éliminatoires</h2>
<p class="help filter-note"><strong>Filtre éliminatoire :</strong> les offres qui ne respectent pas ce filtre sont retirées du scan. C’est distinct des préférences de serveur indicatives ci-dessus.</p>
<p>Filtre actif : <strong>{_escape(active_filter_label)}</strong></p>
<p class="help">Critères appliqués : {_escape(_filter_summary(active_filter))}</p>
<form method="post" action="/filters/select">
<label>Sélectionner un filtre <select name="filter_id">{''.join(options)}</select></label>
<button type="submit">Appliquer le filtre</button>
</form>
<details class="offer-details"><summary>Filtres personnalisés ({len(custom_filters)}/5)</summary>
{('<ul class="filter-list">' + custom_filter_items + '</ul>') if custom_filters else '<p class="help">Aucun filtre personnalisé.</p>'}
</details>
<details class="offer-details"><summary>Créer un filtre manuellement</summary>
<form method="post" action="/filters/create">
<div class="grid">
<label>Nom <input name="name" value="Filtre personnalisé" required></label>
<label>Pays (codes séparés par des virgules) <input name="countries" value="FR"></label>
<label>Cœurs (exact) <input type="number" name="cores" min="1"></label>
<label>Threads (exact) <input type="number" name="threads" min="1"></label>
<label>CPU min (GHz) <input type="number" name="min_cpu_frequency_ghz" min="0" step="0.1"></label>
<label>CPU max (GHz) <input type="number" name="max_cpu_frequency_ghz" min="0" step="0.1"></label>
<label>RAM min (Go) <input type="number" name="min_ram_gb" min="0" step="0.5"></label>
<label>RAM max (Go) <input type="number" name="max_ram_gb" min="0" step="0.5"></label>
<label>Installation max TTC (€) <input type="number" name="max_installation_ttc" min="0" step="0.01"></label>
<label>Loyer récurrent max TTC (€) <input type="number" name="max_recurring_price_ttc" min="0" step="0.01"></label>
<label>Types de disques <input name="disk_types" placeholder="SSD, NVME"></label>
<label>Types exclus <input name="exclude_disk_types" placeholder="SATA"></label>
</div>
<p class="help">Laisser un champ vide pour ne pas l’appliquer. Les filtres CPU et RAM acceptent des bornes min/max ; la plage CPU est comparée à la plage annoncée par OVH.</p>
<button type="submit">Créer et appliquer le filtre</button>
</form>
</details>
<form method="post" action="/filters/generate">
<label>Description du filtre éliminatoire <input name="description" placeholder="Ex. : France, SSD/NVMe, RAM ≥ 64 Go, CPU ≥ 4 GHz, installation ≤ 100 €, loyer récurrent ≤ 80 €" required></label>
<button type="submit">Générer avec le LLM</button>
</form>
<p class="help">{len(custom_filters)}/5 filtres personnalisés. LLM : {llm_status}. Le LLM transforme cette description en filtre éliminatoire, sans modifier tes préférences.</p>
</section>"""
    )
    parts.append(
        f"""<section class="card">
<p class="eyebrow">Notifications</p><h2>Alertes e-mail</h2>
<form method="post" action="/email">
<div class="grid">
<label>Envoi des alertes <select name="email_enabled"><option value="true" {_selected(email_enabled)}>Activées</option><option value="false" {_selected(not email_enabled)}>Désactivées</option></select></label>
<label>Adresse du destinataire <input type="email" name="email_to" value="{_escape(email_to)}" placeholder="alertes@example.com"></label>
<label>Scans automatiques — envoi <select name="email_auto"><option value="true" {_selected(email_auto)}>Oui</option><option value="false" {_selected(not email_auto)}>Non</option></select></label>
<label>Scans manuels — envoi <select name="email_manual"><option value="true" {_selected(email_manual)}>Oui</option><option value="false" {_selected(not email_manual)}>Non</option></select></label>
</div>
<p class="help">Le serveur SMTP et son authentification restent configurés par les variables SMTP. Le destinataire et ces déclencheurs sont enregistrés dans l’application.</p>
<button type="submit">Enregistrer les alertes e-mail</button>
</form>
</section>"""
    )
    parts.append(
        f"""<section class="card settings-wide" id="planification">
<div class="card-header"><div><p class="eyebrow">Automatisation</p><h2>Planification des scans</h2><p class="muted">Définis une plage horaire et un intervalle.</p></div></div>
<form method="post" action="/schedule">
<fieldset><legend>Premier passage</legend>
<label class="check"><input type="checkbox" name="enabled" {schedule_checked}> Activer ce passage</label>
<div class="grid">
<label>Heure de début <input type="number" name="start_hour" min="0" max="23" value="{schedule.start_hour}" required></label>
<label>Heure de fin <input type="number" name="end_hour" min="0" max="23" value="{schedule.end_hour}" required></label>
<label>Toutes les (heures) <input type="number" name="interval_hours" min="1" max="24" value="{schedule.interval_hours}" required></label>
<label>Minute <input type="number" name="minute" min="0" max="59" value="{schedule.minute}" required></label>
</div>
</fieldset>
<fieldset><legend>Second passage (optionnel)</legend>
<label class="check"><input type="checkbox" name="second_enabled" {second_schedule_checked}> Activer un second créneau indépendant</label>
<div class="grid">
<label>Heure de début <input type="number" name="second_start_hour" min="0" max="23" value="{schedule.second_start_hour}" required></label>
<label>Heure de fin <input type="number" name="second_end_hour" min="0" max="23" value="{schedule.second_end_hour}" required></label>
<label>Toutes les (heures) <input type="number" name="second_interval_hours" min="1" max="24" value="{schedule.second_interval_hours}" required></label>
<label>Minute <input type="number" name="second_minute" min="0" max="59" value="{schedule.second_minute}" required></label>
</div>
</fieldset>
<p class="help">Les deux passages fonctionnent indépendamment et se complètent. Exemple : début 0h, fin 23h, intervalle 1 h et minute 32 pour des scans à 00:32, 01:32, etc.</p>
<button type="submit">Enregistrer la planification</button>
</form>
</section>"""
    )
    parts.append('</div>')
    parts.append("</section>")
    parts.append(f'<section class="{results_class}">')

    parts.append(
        '<div class="card-header"><div><p class="eyebrow">Résultats</p><h2>Dernier scan</h2></div><a href="/archives">Voir les archives</a></div>'
    )
    if not history and latest_report is None:
        parts.append('<section class="card">Lancez un scan pour actualiser les disponibilités.</section>')
    else:
        parts.append(
            _render_report(latest_report, reference, latest_index, force_full=True)
        )
    parts.append("</section>")

    if manager.scanning:
        parts.append(
            """<script>
const checkScanStatus = async () => {
  const response = await fetch('/api/status', {cache: 'no-store'});
  const status = await response.json();
  const progressElement = document.getElementById('scan-progress');
  if (!status.scanning) {
    window.location.reload();
  } else {
    if (progressElement) {
      progressElement.textContent = 'Scan en cours… ' + (status.progress || '');
    }
    setTimeout(checkScanStatus, 2000);
  }
};
setTimeout(checkScanStatus, 2000);
</script>"""
        )

    parts.append(_bottom_nav(active, variant_count))
    parts.append(_kofi_footer())
    parts.append("</main></body></html>")
    return "".join(parts)


class ScanRequestHandler(BaseHTTPRequestHandler):
    session_cookie = "scanovhweb_session"

    def _session_token(self) -> str | None:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return None
        cookie = SimpleCookie()
        try:
            cookie.load(raw_cookie)
        except CookieError:
            return None
        morsel = cookie.get(self.session_cookie)
        return morsel.value if morsel else None

    def _has_valid_session(self) -> bool:
        token = self._session_token()
        if not token:
            return False
        with self.server.session_lock:
            expires_at = self.server.sessions.get(token)
            if expires_at is None:
                return False
            if expires_at <= time.time():
                self.server.sessions.pop(token, None)
                return False
        return True

    def _require_auth(self) -> bool:
        if credentials_valid(
            self.headers.get("Authorization", ""),
            self.server.username,
            self.server.password,
        ) or self._has_valid_session():
            return True
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/"):
            encoded = json.dumps({"error": "Authentication required"}).encode("utf-8")
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="scanovhweb"')
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
        else:
            self.send_response(302)
            self.send_header("Location", "/login")
            self.send_header("Content-Length", "0")
            self.end_headers()
        return False

    def _read_form(self) -> dict[str, list[str]]:
        length = int(self.headers.get("Content-Length", "0"))
        return parse_qs(self.rfile.read(length).decode("utf-8"))

    def _handle_login(self) -> None:
        form = self._read_form()
        provided_password = form.get("password", [""])[0]
        if not hmac.compare_digest(provided_password, self.server.password):
            self._html(render_login("Mot de passe incorrect."), status=401)
            return
        token = secrets.token_urlsafe(32)
        expires_in = self.server.session_ttl
        with self.server.session_lock:
            self.server.sessions[token] = time.time() + expires_in
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header(
            "Set-Cookie",
            f"{self.session_cookie}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={expires_in}",
        )
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle_logout(self) -> None:
        token = self._session_token()
        if token:
            with self.server.session_lock:
                self.server.sessions.pop(token, None)
        self.send_response(303)
        self.send_header("Location", "/login")
        self.send_header(
            "Set-Cookie",
            f"{self.session_cookie}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0",
        )
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/login":
            self._html(render_login())
            return
        if path == "/logout":
            self._handle_logout()
            return
        if path not in {"/healthz", "/favicon.ico"} and not self._require_auth():
            return
        if path == "/healthz":
            self._json({"status": "ok"})
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        elif path == "/api/report":
            self._json(self.server.store.report() or {})
        elif path == "/api/history":
            self._json({"scans": self.server.store.scan_history()})
        elif path == "/api/status":
            self._json(
                {
                    "scanning": self.server.manager.scanning,
                    "progress": self.server.store.scan_progress(),
                    "error": self.server.store.last_error(),
                    "report": self.server.store.report(),
                    "schedule": self.server.store.scan_schedule().to_dict(),
                }
            )
        elif path == "/api/servers":
            report = self.server.store.report() or {}
            self._json(
                {
                    "scanned_at": report.get("scanned_at"),
                    "variants": report.get("variants", []),
                    "warnings": report.get("warnings", []),
                }
            )
        elif path == "/archives":
            self._html(render_archives(self.server.store))
        elif path.startswith("/scans/"):
            try:
                index = int(path.rsplit("/", 1)[-1])
                self._html(render_scan_detail(self.server.store, index))
            except (ValueError, IndexError):
                self.send_error(404)
        elif path == "/planification":
            self._redirect()
        elif path in {"/", "/resultats", "/reglages"}:
            active = {
                "/": "accueil",
                "/resultats": "resultats",
                "/reglages": "reglages",
            }[path]
            content = render_dashboard(
                self.server.store,
                self.server.manager,
                self.server.notifier,
                self.server.llm,
                active=active,
            )
            self._html(content)
        else:
            self.send_error(404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/login":
            self._handle_login()
            return
        if path == "/logout":
            self._handle_logout()
            return
        if not self._require_auth():
            return
        form = self._read_form()

        if path == "/reference":
            try:
                current = self.server.store.reference()
                reference = ReferenceConfig(
                    cores=int(form.get("cores", [str(current.cores)])[0]),
                    threads=int(form.get("threads", [str(current.threads)])[0]),
                    ram_gb=int(form.get("ram_gb", [str(current.ram_gb)])[0]),
                    disks=form.get("disks", [current.disks])[0],
                    cpu_frequency=form.get("cpu_frequency", [current.cpu_frequency])[0],
                    cpu_model=form.get("cpu_model", [current.cpu_model])[0],
                    price_ttc=float(
                        form.get("price_ttc", [str(current.price_ttc)])[0].replace(",", ".")
                    ),
                    installation_ht=(
                        optional_float(form["installation_ht"][0])
                        if "installation_ht" in form
                        else current.installation_ht
                    ),
                    installation_ttc=(
                        optional_float(form["installation_ttc"][0])
                        if "installation_ttc" in form
                        else current.installation_ttc
                    ),
                    server_preferences=form.get(
                        "server_preferences", [current.server_preferences]
                    )[0],
                )
                self.server.store.save_reference(reference)
                self.server.store.set_error(None)
            except (TypeError, ValueError) as exc:
                self.server.store.set_error(f"Référence invalide : {exc}")
            self._redirect()
        elif path == "/email":
            try:
                current = self.server.store.email_settings()
                default_enabled = (
                    current.enabled
                    if current.enabled is not None
                    else self.server.notifier.enabled
                )
                default_to = (
                    current.to_address
                    if current.to_address is not None
                    else getattr(self.server.notifier, "to_address", "")
                )
                settings = EmailSettings(
                    enabled=_form_boolean(form, "email_enabled", default_enabled),
                    to_address=form.get("email_to", [default_to or ""])[0].strip(),
                    auto_enabled=_form_boolean(
                        form, "email_auto", current.auto_enabled
                    ),
                    manual_enabled=_form_boolean(
                        form, "email_manual", current.manual_enabled
                    ),
                )
                self.server.store.save_email_settings(settings)
                self.server.store.set_error(None)
            except (TypeError, ValueError) as exc:
                self.server.store.set_error(f"Alertes e-mail invalides : {exc}")
            self._redirect()
        elif path == "/schedule":
            try:
                current = self.server.store.scan_schedule()
                schedule = ScanSchedule(
                    enabled=form.get("enabled", [""])[0].lower()
                    in {"1", "true", "yes", "on"},
                    start_hour=int(
                        form.get("start_hour", [str(current.start_hour)])[0]
                    ),
                    end_hour=int(form.get("end_hour", [str(current.end_hour)])[0]),
                    interval_hours=int(
                        form.get("interval_hours", [str(current.interval_hours)])[0]
                    ),
                    minute=int(form.get("minute", [str(current.minute)])[0]),
                    second_enabled=form.get("second_enabled", [""])[0].lower()
                    in {"1", "true", "yes", "on"},
                    second_start_hour=int(
                        form.get("second_start_hour", [str(current.second_start_hour)])[0]
                    ),
                    second_end_hour=int(
                        form.get("second_end_hour", [str(current.second_end_hour)])[0]
                    ),
                    second_interval_hours=int(
                        form.get(
                            "second_interval_hours",
                            [str(current.second_interval_hours)],
                        )[0]
                    ),
                    second_minute=int(
                        form.get("second_minute", [str(current.second_minute)])[0]
                    ),
                )
                self.server.store.save_scan_schedule(schedule)
                self.server.store.set_error(None)
            except (TypeError, ValueError) as exc:
                self.server.store.set_error(f"Planification invalide : {exc}")
            self._redirect()
        elif path == "/scan":
            self.server.manager.start_scan()
            self._redirect()
        elif path == "/filters/select":
            filter_id = form.get("filter_id", ["france_8_16"])[0]
            self.server.store.set_active_filter(filter_id)
            self._redirect()
        elif path == "/filters/delete":
            filter_id = form.get("filter_id", [""])[0]
            try:
                self.server.store.delete_custom_filter(filter_id)
                self.server.store.set_error(None)
            except ValueError as exc:
                self.server.store.set_error(str(exc))
            self._redirect()
        elif path == "/filters/create":
            try:
                def optional_int(key: str) -> int | None:
                    value = form.get(key, [""])[0].strip()
                    return int(value) if value else None

                def optional_number(key: str) -> float | None:
                    return optional_float(form.get(key, [""])[0])

                countries = [
                    country.strip().upper()
                    for country in form.get("countries", [""])[0].split(",")
                    if country.strip()
                ]
                filter = Filters(
                    id=uuid.uuid4().hex,
                    name=form.get("name", ["Filtre personnalisé"])[0]
                    or "Filtre personnalisé",
                    countries=countries,
                    cores=optional_int("cores"),
                    threads=optional_int("threads"),
                    min_cpu_frequency_ghz=optional_number(
                        "min_cpu_frequency_ghz"
                    ),
                    max_cpu_frequency_ghz=optional_number(
                        "max_cpu_frequency_ghz"
                    ),
                    min_ram_gb=optional_number("min_ram_gb"),
                    max_ram_gb=optional_number("max_ram_gb"),
                    max_installation_ttc=optional_number("max_installation_ttc"),
                    max_recurring_price_ttc=optional_number(
                        "max_recurring_price_ttc"
                    ),
                    custom=True,
                    disk_types=normalize_disk_types(
                        form.get("disk_types", [""])[0]
                    ),
                    exclude_disk_types=normalize_disk_types(
                        form.get("exclude_disk_types", [""])[0]
                    ),
                )
                self.server.store.save_custom_filter(filter)
                self.server.store.set_active_filter(filter.id)
                self.server.store.set_error(None)
            except (TypeError, ValueError) as exc:
                self.server.store.set_error(f"Filtre invalide : {exc}")
            self._redirect()
        elif path == "/filters/generate":
            description = form.get("description", [""])[0]
            try:
                if not self.server.llm or not self.server.llm.enabled:
                    raise RuntimeError("LLM non configuré : vérifiez LLM_PROVIDER, LLM_BASE_URL, LLM_MODEL et LLM_API_KEY")
                filter = self.server.llm.generate_filter(description)
                self.server.store.save_custom_filter(filter)
                self.server.store.set_active_filter(filter.id)
            except Exception as exc:
                logger.exception("Custom filter generation failed: %s", exc)
                self.server.store.set_error(str(exc))
            self._redirect()
        else:
            self.send_error(404)

    def _redirect(self):
        path = self.path.split("?", 1)[0]
        location = {
            "/planification": "/reglages#planification",
            "/schedule": "/reglages#planification",
            "/reference": "/reglages",
            "/email": "/reglages",
            "/filters/select": "/reglages",
            "/filters/delete": "/reglages",
            "/filters/create": "/reglages",
            "/filters/generate": "/reglages",
        }.get(path, "/")
        self.send_response(303)
        self.send_header("Location", location)
        self.end_headers()

    def _html(self, content: str, status: int = 200):
        encoded = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _json(self, value):
        encoded = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


class ScanHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, store: StateStore, manager: ScanManager, notifier: EmailNotifier, llm: LLMClient, username: str = "admin", password: str = "NASC"):
        self.store = store
        self.manager = manager
        self.notifier = notifier
        self.llm = llm
        self.username = username
        self.password = password
        self.sessions: dict[str, float] = {}
        self.session_lock = Lock()
        self.session_ttl = 12 * 60 * 60
        super().__init__(address, ScanRequestHandler)
