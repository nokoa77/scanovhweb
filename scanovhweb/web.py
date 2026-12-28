import base64
import binascii
import html
import hmac
import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from .llm import LLMClient
from .manager import ScanManager
from .models import Filters, ReferenceConfig, ScanSchedule
from .notifier import EmailNotifier
from .storage import StateStore
from .timezone import get_timezone

PAGE_CSS = """
:root{--ink:#17233c;--muted:#667085;--primary:#5b5bd6;--primary-dark:#4343a6;--accent:#0e9f8a;--accent-soft:#e6f7f3;--danger:#c4320a;--warning:#8a5a00;--bg:#f4f6fb;--card:#fff;--line:#e4e7ec;--soft:#f8f9fc}
*{box-sizing:border-box}body{font-family:Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:0;background:var(--bg);color:var(--ink);line-height:1.5}main{max-width:1400px;margin:auto;padding:1.5rem}a{color:var(--primary);text-decoration:none}a:hover{text-decoration:underline}.app-header{display:flex;justify-content:space-between;align-items:flex-start;gap:1rem;margin-bottom:1.25rem}.eyebrow{text-transform:uppercase;letter-spacing:.08em;font-size:.75rem;font-weight:700;color:var(--primary);margin:0 0 .25rem}h1{font-size:clamp(1.7rem,4vw,2.5rem);line-height:1.1;margin:.2rem 0 .5rem;color:var(--ink)}h2{font-size:1.15rem;margin:0 0 .75rem}.header-meta,.muted,small,.help{color:var(--muted)}.status-pill{display:inline-flex;align-items:center;gap:.4rem;background:var(--accent-soft);color:#087b6c;padding:.4rem .7rem;border-radius:999px;font-size:.8rem;font-weight:700;white-space:nowrap}.status-pill::before{content:"";width:.5rem;height:.5rem;border-radius:50%;background:var(--accent)}.top-nav{display:flex;gap:.5rem;flex-wrap:wrap;margin:0 0 1rem}.top-nav a{padding:.45rem .75rem;border:1px solid var(--line);border-radius:.6rem;background:white;font-weight:600}.card{background:var(--card);padding:1.25rem;margin:1rem 0;border:1px solid var(--line);border-radius:1rem;box-shadow:0 4px 16px #17233c08}.card-header{display:flex;justify-content:space-between;gap:1rem;align-items:flex-start}.card-header p{margin:.2rem 0 0}.hero{background:linear-gradient(135deg,#17233c,#343a78);color:white;border:0}.hero h2,.hero p{color:white}.hero .muted{color:#d9def5}.hero .status-pill{background:#ffffff20;color:white}.hero .status-pill::before{background:#6ee7d0}.hero button{background:white;color:var(--ink);border-color:white}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:.8rem}.settings-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:1rem}.settings-grid .card{margin:0}label{display:block;font-size:.88rem;font-weight:600}input,select{width:100%;padding:.65rem .7rem;margin-top:.3rem;border:1px solid #cfd4df;border-radius:.55rem;background:white;color:var(--ink);font:inherit}input:focus,select:focus{outline:3px solid #5b5bd622;border-color:var(--primary)}.check{display:flex;align-items:center;gap:.55rem;font-weight:600}.check input{width:auto;margin:0;accent-color:var(--primary)}button,.button{display:inline-block;padding:.65rem 1rem;margin-top:.8rem;cursor:pointer;background:var(--primary);color:white;border:1px solid var(--primary);border-radius:.6rem;font-weight:700}button:hover{background:var(--primary-dark)}button.secondary{background:white;color:var(--primary)}button:disabled{opacity:.55;cursor:not-allowed}.help{font-size:.82rem;margin:.65rem 0}.error{color:var(--danger);background:#fff1f0;padding:.75rem;border-radius:.6rem}.warning{color:var(--warning)}small{color:var(--muted)}.badge{display:inline-block;padding:.15rem .45rem;border-radius:.4rem;background:#eef0ff;color:var(--primary);font-size:.75rem;font-weight:700}.badge.new{background:#fff4cc;color:#8a5a00}.iso{background:#f0fdf9;border-color:#b7e7dc}.schedule-summary{display:flex;gap:.5rem;flex-wrap:wrap;margin:.5rem 0}.schedule-summary span{background:var(--soft);border:1px solid var(--line);padding:.35rem .55rem;border-radius:.5rem;font-size:.85rem}.hero .schedule-summary span{background:#ffffff12;border-color:#ffffff30;color:white}.table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:.75rem}table{border-collapse:collapse;width:100%;background:white}th,td{padding:.7rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{background:#eef0ff;color:var(--ink);font-size:.8rem}tr.new{background:#fff9e6}tbody tr:last-child td{border-bottom:0}@media(max-width:700px){main{padding:1rem}.app-header{display:block}.status-pill{margin-top:.75rem}.card{padding:1rem;border-radius:.8rem}.settings-grid{grid-template-columns:1fr}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.table-wrap{border:0;overflow:visible}table,tbody,tr,td{display:block;width:100%}thead{display:none}tr{margin-bottom:1rem;border:1px solid var(--line);border-radius:.75rem;overflow:hidden;background:white}td{display:flex;justify-content:space-between;gap:1rem;padding:.55rem .7rem;border-bottom:1px solid var(--line)}td:last-child{border-bottom:0}td::before{content:attr(data-label);font-weight:700;color:var(--muted);flex:0 0 42%}td>*{min-width:0}th,td{font-size:.9rem}.top-nav a{flex:1;text-align:center}}
"""


def _escape(value) -> str:
    return html.escape(str(value), quote=True)


def _price(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.2f} €".replace(".", ",")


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


def _selected(condition: bool) -> str:
    return "selected" if condition else ""


def _schedule_description(schedule: ScanSchedule) -> str:
    if not schedule.enabled:
        return "Scans automatiques désactivés"
    frequency = (
        "Toutes les heures"
        if schedule.interval_hours == 1
        else f"Toutes les {schedule.interval_hours} heures"
    )
    return (
        f"{frequency}, de {schedule.start_hour:02d}h à {schedule.end_hour:02d}h, "
        f"à {schedule.minute:02d} min"
    )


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
        return f"""<section class="card iso">
<p><strong>ISO</strong> — scan identique au précédent. <a href="/scans/{index}">Voir le détail</a></p>
</section>"""

    variants = report.get("variants", [])
    new_keys = set(report.get("new_keys", []))
    parts = [
        f"""<section class="card">
<h2>Résultats — {_escape(_format_scan_date(report.get('scanned_at', '')))} ({_source(report)})</h2>
<p>{len(variants)} variante(s) commandable(s).</p>
"""
    ]

    if variants:
        parts.append(
            """<div class="table-wrap"><table><thead><tr>
<th>Serveur</th><th>CPU</th><th>CPU base</th><th>CPU max</th><th>RAM</th><th>Disques</th><th>Ville</th>
<th>Disponibilité</th><th>Prix TTC</th><th>Écart référence</th><th>Analyse LLM</th><th>Lien</th>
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
<td data-label="Écart référence">{difference}</td>
<td data-label="Analyse LLM">{_escape(variant.get('llm_analysis') or '—')}</td>
<td data-label="Lien"><a href="{_escape(variant.get('page_url', ''))}" target="_blank" rel="noopener">Ouvrir</a></td>
</tr>"""
            )
        parts.append("</tbody></table></div>")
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


def _page(title: str, content: str) -> str:
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(title)}</title><style>{PAGE_CSS}</style></head>
<body><main><header class="app-header"><div><p class="eyebrow">scanovhweb</p><h1>{_escape(title)}</h1></div><span class="status-pill">Loopback</span></header><nav class="top-nav" aria-label="Navigation"><a href="/">Accueil</a><a href="/archives">Archives</a></nav>{content}</main></body></html>"""


def render_archives(store: StateStore) -> str:
    history = store.scan_history()
    rows = []
    for index, report in enumerate(history):
        rows.append(
            f"""<tr><td data-label="#">{index}</td><td data-label="Date">{_escape(_format_scan_date(report.get('scanned_at', '')))}</td>
<td data-label="Type">{_source(report)}</td><td data-label="Variantes">{len(report.get('variants', []))}</td>
<td data-label="ISO">{'ISO' if report.get('identical') else ''}</td><td data-label="Détail"><a href="/scans/{index}">Détail</a></td></tr>"""
        )
    content = f"""<p><a href="/">Retour à l’accueil</a></p>
<div class="table-wrap"><table><thead><tr><th>#</th><th>Date</th><th>Type</th><th>Variantes</th><th>ISO</th><th>Détail</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>"""
    return _page("Archives des scans", content)


def render_scan_detail(store: StateStore, index: int) -> str:
    history = store.scan_history()
    if index < 0 or index >= len(history):
        raise IndexError(index)
    content = f"""<p><a href="/">Retour à l’accueil</a> · <a href="/archives">Archives des scans</a></p>
{_render_report(history[index], store.reference(), index, force_full=True)}"""
    return _page("Détail du scan", content)


def render_dashboard(store: StateStore, manager: ScanManager, notifier: EmailNotifier, llm: LLMClient | None = None) -> str:
    reference = store.reference()
    error = store.last_error()
    last_auto_scan = store.last_auto_scan()
    progress = store.scan_progress()
    history = store.scan_history()
    active_filter = store.active_filter()
    custom_filters = store.custom_filters()
    schedule = store.scan_schedule()
    timezone = get_timezone()
    schedule_text = _schedule_description(schedule)
    schedule_checked = "checked" if schedule.enabled else ""

    if manager.scanning:
        status = f"Scan en cours… {_escape(progress or '')}"
    else:
        status = "Prêt"
    disabled = "disabled" if manager.scanning else ""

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
<nav class="top-nav" aria-label="Navigation"><a href="/">Accueil</a><a href="/archives">Archives des scans</a></nav>
"""
    ]

    if error:
        parts.append(f'<p class="error">Erreur : {_escape(error)}</p>')

    parts.append(
        f"""<section class="card hero">
<div class="card-header"><div><p class="eyebrow">Surveillance OVH</p><h2>Contrôle des scans</h2><p class="muted">Lance un scan ou consulte les dernières disponibilités.</p></div><span class="status-pill">Local</span></div>
<div class="schedule-summary"><span>{_escape(schedule_text)}</span><span>fuseau {_escape(timezone.key)}</span></div>
<form method="post" action="/scan"><button type="submit" {disabled}>Lancer un scan maintenant</button></form>
<p id="scan-progress" aria-live="polite">{status}</p>
<p class="muted">Notifications email : {'activées' if notifier.enabled else 'désactivées'}.
{'SMTP incomplet.' if notifier.enabled and not notifier.configured else ''}<br>
Dernier scan automatique : {_escape(_format_scan_date(last_auto_scan) if last_auto_scan else 'jamais')}</p>
</section>"""
    )

    parts.append(
        f"""<section class="card" id="planification">
<div class="card-header"><div><p class="eyebrow">Automatisation</p><h2>Planification des scans</h2><p class="muted">Définis une plage horaire et un intervalle.</p></div></div>
<form method="post" action="/schedule">
<label class="check"><input type="checkbox" name="enabled" {schedule_checked}> Activer les scans automatiques</label>
<div class="grid">
<label>Heure de début <input type="number" name="start_hour" min="0" max="23" value="{schedule.start_hour}" required></label>
<label>Heure de fin <input type="number" name="end_hour" min="0" max="23" value="{schedule.end_hour}" required></label>
<label>Toutes les (heures) <input type="number" name="interval_hours" min="1" max="24" value="{schedule.interval_hours}" required></label>
<label>Minute <input type="number" name="minute" min="0" max="59" value="{schedule.minute}" required></label>
</div>
<p class="help">Exemple : début 0h, fin 23h, intervalle 1 h et minute 32 pour des scans à 00:32, 01:32, etc.</p>
<button type="submit">Enregistrer la planification</button>
</form>
</section>"""
    )

    options = [
        f'<option value="france_8_16" {_selected(active_filter.id == "france_8_16")}>France + 8c/16t</option>',
        f'<option value="france_all" {_selected(active_filter.id == "france_all")}>Tous les serveurs France</option>',
    ]
    for custom_filter in custom_filters:
        options.append(
            f'<option value="{_escape(custom_filter.id)}" {_selected(active_filter.id == custom_filter.id)}>{_escape(custom_filter.name)}</option>'
        )
    llm_status = "activé" if llm and llm.enabled else "désactivé"

    parts.append('<div class="settings-grid">')
    parts.append(
        f"""<section class="card">
<p class="eyebrow">Configuration</p><h2>Serveur de référence</h2>
<form method="post" action="/reference">
<div class="grid">
<label>Cœurs <input type="number" name="cores" value="{reference.cores}" required></label>
<label>Threads <input type="number" name="threads" value="{reference.threads}" required></label>
<label>RAM (Go) <input type="number" name="ram_gb" value="{reference.ram_gb}" required></label>
<label>Disques <input name="disks" value="{_escape(reference.disks)}" required></label>
<label>Fréquence CPU <input name="cpu_frequency" value="{_escape(reference.cpu_frequency)}" required></label>
<label>Modèle CPU <input name="cpu_model" value="{_escape(reference.cpu_model)}" required></label>
<label>Prix TTC (€) <input name="price_ttc" value="{reference.price_ttc}" required></label>
</div>
<button type="submit">Enregistrer la référence</button>
</form>
</section>"""
    )
    parts.append(
        f"""<section class="card">
<p class="eyebrow">Configuration</p><h2>Filtres</h2>
<p>Filtre actif : <strong>{_escape(active_filter.name)}</strong></p>
<form method="post" action="/filters/select">
<label>Sélectionner un filtre <select name="filter_id">{''.join(options)}</select></label>
<button type="submit">Appliquer le filtre</button>
</form>
<form method="post" action="/filters/generate">
<label>Description du filtre <input name="description" placeholder="ex : sélectionne les serveurs en Allemagne" required></label>
<button type="submit">Générer avec le LLM</button>
</form>
<p class="help">{len(custom_filters)}/5 filtres personnalisés. LLM : {llm_status}.</p>
</section>"""
    )
    parts.append('</div>')

    parts.append(
        '<div class="card-header"><div><p class="eyebrow">Résultats</p><h2>Historique des scans</h2></div><a href="/archives">Voir toutes les archives</a></div>'
    )
    if not history:
        parts.append('<section class="card">Lancez un scan pour actualiser les disponibilités.</section>')
    else:
        start = max(0, len(history) - 10)
        for index in range(len(history) - 1, start - 1, -1):
            parts.append(_render_report(history[index], reference, index))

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

    parts.append("</main></body></html>")
    return "".join(parts)


class ScanRequestHandler(BaseHTTPRequestHandler):
    def _require_auth(self) -> bool:
        if credentials_valid(
            self.headers.get("Authorization", ""),
            self.server.username,
            self.server.password,
        ):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="scanovhweb"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_GET(self):
        path = self.path.split("?", 1)[0]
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
        elif path == "/":
            content = render_dashboard(
                self.server.store,
                self.server.manager,
                self.server.notifier,
                self.server.llm,
            )
            self._html(content)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._require_auth():
            return
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length", "0"))
        form = parse_qs(self.rfile.read(length).decode("utf-8"))

        if path == "/reference":
            try:
                reference = ReferenceConfig(
                    cores=int(form.get("cores", ["6"])[0]),
                    threads=int(form.get("threads", ["12"])[0]),
                    ram_gb=int(form.get("ram_gb", ["32"])[0]),
                    disks=form.get("disks", ["2x512 SSD NVMe"])[0],
                    cpu_frequency=form.get("cpu_frequency", ["3,3-4,5"])[0],
                    cpu_model=form.get("cpu_model", ["Xeon-E 2136"])[0],
                    price_ttc=float(
                        form.get("price_ttc", ["42.76"])[0].replace(",", ".")
                    ),
                )
                self.server.store.save_reference(reference)
                self.server.store.set_error(None)
            except (TypeError, ValueError) as exc:
                self.server.store.set_error(f"Référence invalide : {exc}")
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
        elif path == "/filters/generate":
            description = form.get("description", [""])[0]
            try:
                if not self.server.llm or not self.server.llm.enabled:
                    raise RuntimeError("LLM non configuré : renseignez LLM_API_KEY dans .env")
                filter = self.server.llm.generate_filter(description)
                self.server.store.save_custom_filter(filter)
                self.server.store.set_active_filter(filter.id)
            except Exception as exc:
                self.server.store.set_error(str(exc))
            self._redirect()
        else:
            self.send_error(404)

    def _redirect(self):
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def _html(self, content: str):
        encoded = content.encode("utf-8")
        self.send_response(200)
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
        super().__init__(address, ScanRequestHandler)
