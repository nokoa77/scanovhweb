import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from .manager import ScanManager
from .models import Filters, ReferenceConfig
from .notifier import EmailNotifier
from .storage import StateStore


def _escape(value) -> str:
    return html.escape(str(value), quote=True)


def _price(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.2f} €".replace(".", ",")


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


def _checked(value: bool) -> str:
    return "checked" if value else ""


def render_dashboard(store: StateStore, manager: ScanManager, notifier: EmailNotifier) -> str:
    reference = store.reference()
    filters = store.filters()
    report = store.report()
    error = store.last_error()
    last_auto_scan = store.last_auto_scan()
    progress = store.scan_progress()

    parts = [
        """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>scanovhweb</title>
<style>
body{font-family:system-ui,sans-serif;margin:2rem;background:#f6f7f9;color:#17202a}
main{max-width:1400px;margin:auto}.card{background:white;padding:1rem;margin:1rem 0;border-radius:8px;box-shadow:0 1px 3px #0001}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:.7rem}label{display:block;font-size:.9rem}input{width:100%;padding:.4rem;box-sizing:border-box}
button{padding:.6rem 1rem;margin-top:.7rem;cursor:pointer}table{border-collapse:collapse;width:100%;background:white}th,td{padding:.55rem;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}th{background:#eef1f4}tr.new{background:#fff4cc}.error{color:#b00020}.warning{color:#8a5a00}small{color:#667085}a{color:#0645ad}
</style>
</head>
<body><main>
<h1>scanovhweb</h1>
<p>Application locale loopback-only. Scans automatiques à 9h, 12h, 15h et 18h (heure locale du serveur).</p>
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

    parts.append(
        f"""<section class="card">
<h2>Filtres</h2>
<form method="post" action="/filters">
<label><input type="checkbox" name="cores_8_16" value="1" {_checked(filters.cores_8_16)}> 8 cœurs / 16 threads (défaut)</label>
<label><input type="checkbox" name="under_60" value="1" {_checked(filters.under_60)}> Moins de 60 € TTC</label>
<button type="submit">Enregistrer les filtres</button>
</form>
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
<p>{status}</p>
<p>Notifications email : {'activées' if notifier.enabled else 'désactivées'}.
{'SMTP incomplet.' if notifier.enabled and not notifier.configured else ''}</p>
<p>Dernier scan automatique : {_escape(last_auto_scan or 'jamais')}</p>
</section>"""
    )

    if report is None:
        parts.append('<section class="card">Lancez un scan pour actualiser les disponibilités.</section>')
    else:
        variants = report.get("variants", [])
        new_keys = set(report.get("new_keys", []))
        parts.append(
            f"""<section class="card">
<h2>Résultats — {_escape(report.get('scanned_at', ''))}</h2>
<p>{len(variants)} variante(s) commandable(s).</p>
"""
        )
        if variants:
            parts.append(
                """<table><thead><tr>
<th>Serveur</th><th>CPU</th><th>RAM</th><th>Disques</th><th>Ville</th>
<th>Disponibilité</th><th>Prix TTC</th><th>Écart référence</th><th>Lien</th>
</tr></thead><tbody>"""
            )
            for variant in variants:
                key = variant.get("key", "")
                row_class = ' class="new"' if key in new_keys else ""
                new_badge = ' <strong>Nouvelle</strong>' if key in new_keys else ""
                price_ttc = variant.get("price_ttc")
                difference = "—"
                if price_ttc is not None:
                    delta = price_ttc - reference.price_ttc
                    difference = f"{delta:+.2f} €".replace(".", ",")
                parts.append(
                    f"""<tr{row_class}>
<td>{_escape(variant.get('server', ''))}{new_badge}<br><small>{_escape(variant.get('plan_code', ''))}</small></td>
<td>{_escape(variant.get('cpu_model', ''))}<br><small>{variant.get('cores', '')} c / {variant.get('threads', '')} t</small></td>
<td>{_escape(variant.get('ram', ''))}</td>
<td>{_escape(variant.get('disks', ''))}</td>
<td>{_escape(variant.get('location', ''))}</td>
<td>{_escape(_availability_label(variant.get('availability', '')))}</td>
<td>{_price(price_ttc)}</td>
<td>{difference}</td>
<td><a href="{_escape(variant.get('page_url', ''))}" target="_blank" rel="noopener">Ouvrir</a></td>
</tr>"""
                )
            parts.append("</tbody></table>")
        else:
            parts.append("<p>Aucune variante commandable avec les filtres actuels.</p>")

        warnings = report.get("warnings", [])
        if warnings:
            parts.append('<p class="warning">Avertissements :</p><ul>')
            for warning in warnings:
                parts.append(f"<li>{_escape(warning)}</li>")
            parts.append("</ul>")
        parts.append("</section>")

    if manager.scanning:
        parts.append(
            """<script>
const checkScanStatus = async () => {
  const response = await fetch('/api/status', {cache: 'no-store'});
  const status = await response.json();
  if (!status.scanning) {
    window.location.reload();
  } else {
    setTimeout(checkScanStatus, 2000);
  }
};
setTimeout(checkScanStatus, 2000);
</script>"""
        )

    parts.append("</main></body></html>")
    return "".join(parts)


class ScanRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            self._json({"status": "ok"})
        elif path == "/api/report":
            self._json(self.server.store.report() or {})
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
        elif path == "/":
            content = render_dashboard(
                self.server.store, self.server.manager, self.server.notifier
            )
            self._html(content)
        else:
            self.send_error(404)

    def do_POST(self):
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
        elif path == "/filters":
            filters = Filters(
                cores_8_16="cores_8_16" in form,
                under_60="under_60" in form,
            )
            if not filters.cores_8_16 and not filters.under_60:
                filters.cores_8_16 = True
            self.server.store.save_filters(filters)
            self._redirect()
        elif path == "/scan":
            self.server.manager.start_scan()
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

    def __init__(self, address, store: StateStore, manager: ScanManager, notifier: EmailNotifier):
        self.store = store
        self.manager = manager
        self.notifier = notifier
        super().__init__(address, ScanRequestHandler)
