import os
import smtplib
from email.message import EmailMessage

from .models import OfferVariant


class EmailNotifier:
    def __init__(self, env=None):
        env = env if env is not None else os.environ
        self.enabled = env.get("EMAIL_ENABLED", "false").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        self.host = env.get("SMTP_HOST", "")
        self.port = int(env.get("SMTP_PORT", "587") or 587)
        self.user = env.get("SMTP_USER", "")
        self.password = env.get("SMTP_PASSWORD", "")
        self.from_address = env.get("SMTP_FROM", "scanovhweb@localhost")
        self.to_address = env.get("SMTP_TO", "")
        self.use_tls = env.get("SMTP_USE_TLS", "true").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

    @property
    def configured(self) -> bool:
        return bool(self.host and self.to_address)

    @staticmethod
    def _price(value: float | None) -> str:
        if value is None:
            return "Non précisée"
        return f"{value:.2f} €".replace(".", ",")

    def send_new(self, variants: list[OfferVariant]) -> None:
        if not self.enabled or not variants:
            return
        if not self.configured:
            raise RuntimeError("EMAIL_ENABLED=true mais SMTP_HOST ou SMTP_TO manquant")

        message = EmailMessage()
        message["Subject"] = f"{len(variants)} nouvelle(s) offre(s) OVHcloud"
        message["From"] = self.from_address
        message["To"] = self.to_address

        lines = ["Nouvelles offres OVHcloud disponibles :", ""]
        for variant in variants:
            lines.append(
                f"- {variant.server} | {variant.ram} | {variant.disks} | "
                f"{variant.location} | {variant.availability}"
            )
            lines.append(f"  Prix TTC : {self._price(variant.price_ttc)}")
            lines.append(f"  {variant.page_url}")
            lines.append("")
        message.set_content("\n".join(lines))

        with smtplib.SMTP(self.host, self.port, timeout=30) as smtp:
            if self.use_tls:
                smtp.starttls()
            if self.user:
                smtp.login(self.user, self.password)
            smtp.send_message(message)
