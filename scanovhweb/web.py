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
from .models import Filters, ReferenceConfig
from .notifier import EmailNotifier
from .storage import StateStore
from .timezone import get_timezone

PAGE_CSS = """
:root{--yellow:#F7D02C;--red:#EE1515;--blue:#2A75BB}
body{font-family:system-ui,sans-serif;margin:2rem;background:#f6f7f9;color:#17202a}
main{max-width:1400px;margin:auto}.card{background:white;padding:1rem;margin:1rem 0;border-radius:8px;box-shadow:0 1px 3px #0001}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:.7rem}label{display:block;font-size:.9rem}input,select{width:100%;padding:.4rem;box-sizing:border-box}
button{padding:.6rem 1rem;margin-top:.7rem;cursor:pointer;background:var(--yellow);color:#17202a;border:1px solid var(--red)}
h1{color:var(--red)}table{border-collapse:collapse;width:100%;background:white}th,td{padding:.55rem;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}th{background:var(--yellow)}tr.new{background:#FFF4CC}.error{color:#B00020}.warning{color:#8A5A00}small{color:#667085}a{color:var(--blue)}.iso{background:#FFF8D6}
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
            """<table><thead><tr>
<th>Serveur</th><th>CPU</th><th>CPU base</th><th>CPU max</th><th>RAM</th><th>Disques</th><th>Ville</th>
<th>Disponibilité</th><th>Prix TTC</th><th>Écart référence</th><th>Analyse LLM</th><th>Lien</th>
</tr></thead><tbody>"""
        )
        for variant in variants:
            key = variant.get("key", "")
            row_class = ' class="new"' if key in new_keys else ""
            new_badge = ' <strong>Nouvelle</strong>' if key in new_keys else ""
            cpu_base, cpu_max = _cpu_speeds(variant.get("cpu_frequency", ""))
            price_ttc = variant.get("price_ttc")
            difference = "—"
            if price_ttc is not None:
                delta = price_ttc - reference.price_ttc
                difference = f"{delta:+.2f} €".replace(".", ",")
            parts.append(
                f"""<tr{row_class}>
<td>{_escape(variant.get('server', ''))}{new_badge}<br><small>{_escape(variant.get('plan_code', ''))}</small></td>
<td>{_escape(variant.get('cpu_model', ''))}<br><small>{variant.get('cores', '')} c / {variant.get('threads', '')} t</small></td>
<td>{_escape(_format_ghz(cpu_base))}</td>
<td>{_escape(_format_ghz(cpu_max))}</td>
<td>{_escape(variant.get('ram', ''))}</td>
<td>{_escape(variant.get('disks', ''))}</td>
<td>{_escape(variant.get('location', ''))}</td>
<td>{_escape(_availability_label(variant.get('availability', '')))}</td>
<td>{_price(price_ttc)}</td>
<td>{difference}</td>
<td>{_escape(variant.get('llm_analysis') or '—')}</td>
<td><a href="{_escape(variant.get('page_url', ''))}" target="_blank" rel="noopener">Ouvrir</a></td>
</tr>"""
            )
        parts.append("</tbody></table>")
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
<body><main><h1>{_escape(title)}</h1>{content}</main></body></html>"""


def render_archives(store: StateStore) -> str:
    history = store.scan_history()
    rows = []
    for index, report in enumerate(history):
        rows.append(
            f"""<tr><td>{index}</td><td>{_escape(_format_scan_date(report.get('scanned_at', '')))}</td>
<td>{_source(report)}</td><td>{len(report.get('variants', []))}</td>
<td>{'ISO' if report.get('identical') else ''}</td><td><a href="/scans/{index}">Détail</a></td></tr>"""
        )
    content = f"""<p><a href="/">Retour à l’accueil</a></p>
<table><thead><tr><th>#</th><th>Date</th><th>Type</th><th>Variantes</th><th>ISO</th><th>Détail</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>"""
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
    timezone = get_timezone()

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
<h1>scanovhweb</h1>
<p>Application locale loopback-only. Scans automatiques à 9h, 12h, 15h et 18h (fuseau {_escape(timezone.key)}).</p>
<p>Historique des scans, du plus récent au plus ancien.</p>
"""
    ]

    if error:
        parts.append(f'<p class="error">Erreur : {_escape(error)}</p>')

    parts.append(
        f"""<section class="card">
<h2>Serveur de référence</h2>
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

    options = [
        f'<option value="france_8_16" {_selected(active_filter.id == "france_8_16")}>France + 8c/16t</option>',
        f'<option value="france_all" {_selected(active_filter.id == "france_all")}>Tous les serveurs France</option>',
    ]
    for custom_filter in custom_filters:
        options.append(
            f'<option value="{_escape(custom_filter.id)}" {_selected(active_filter.id == custom_filter.id)}>{_escape(custom_filter.name)}</option>'
        )
    llm_status = "activé" if llm and llm.enabled else "désactivé"
    parts.append(
        f"""<section class="card">
<h2>Filtres</h2>
<p>Filtre actif : <strong>{_escape(active_filter.name)}</strong></p>
<form method="post" action="/filters/select">
<select name="filter_id">{''.join(options)}</select>
<button type="submit">Appliquer le filtre</button>
</form>
<form method="post" action="/filters/generate">
<input name="description" placeholder="ex : sélectionne les serveurs en Allemagne" required>
<button type="submit">Générer avec le LLM</button>
</form>
<p>{len(custom_filters)}/5 filtres personnalisés. LLM : {llm_status}.</p>
</section>"""
    )

    if manager.scanning:
        status = f"Scan en cours… {_escape(progress or '')}"
    else:
        status = "Prêt"
    disabled = "disabled" if manager.scanning else ""
    parts.append(
        f"""<section class="card">
<form method="post" action="/scan"><button type="submit" {disabled}>Lancer un scan</button></form>
<p id="scan-progress" aria-live="polite">{status}</p>
<p>Notifications email : {'activées' if notifier.enabled else 'désactivées'}.
{'SMTP incomplet.' if notifier.enabled and not notifier.configured else ''}</p>
<p>Dernier scan automatique : {_escape(_format_scan_date(last_auto_scan) if last_auto_scan else 'jamais')}</p>
</section>"""
    )

    if not history:
        parts.append('<section class="card">Lancez un scan pour actualiser les disponibilités.</section>')
    else:
        start = max(0, len(history) - 10)
        for index in range(len(history) - 1, start - 1, -1):
            parts.append(_render_report(history[index], reference, index))
        if len(history) > 10:
            parts.append('<p><a href="/archives">Archives des scans</a></p>')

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
