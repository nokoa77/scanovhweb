import logging
import os
import smtplib
from email.message import EmailMessage

from .models import OfferVariant

logger = logging.getLogger(__name__)


class EmailNotifier:
    def __init__(self, env=None, store=None):
        env = env if env is not None else os.environ
        self.store = store
        self._env_enabled = env.get("EMAIL_ENABLED", "false").strip().lower() in {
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
        self._env_to_address = env.get("SMTP_TO", "")
        self.use_tls = env.get("SMTP_USE_TLS", "true").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        self.use_ssl = env.get("SMTP_USE_SSL", "false").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        self.timeout = int(env.get("SMTP_TIMEOUT", "30") or 30)

    @property
    def settings(self):
        return self.store.email_settings() if self.store is not None else None

    @property
    def enabled(self) -> bool:
        settings = self.settings
        if settings is not None and settings.enabled is not None:
            return settings.enabled
        return self._env_enabled

    @property
    def to_address(self) -> str:
        settings = self.settings
        if settings is not None and settings.to_address is not None:
            return settings.to_address
        return self._env_to_address

    @property
    def configured(self) -> bool:
        return bool(self.host and self.to_address)

    def allows(self, auto: bool = False) -> bool:
        if not self.enabled:
            return False
        settings = self.settings
        if settings is not None:
            if auto and not settings.auto_enabled:
                return False
            if not auto and not settings.manual_enabled:
                return False
        return True

    @staticmethod
    def _price(value: float | None) -> str:
        if value is None:
            return "Non précisée"
        return f"{value:.2f} €".replace(".", ",")

    def send_new(self, variants: list[OfferVariant], auto: bool = False) -> None:
        if not self.allows(auto) or not variants:
            return
        if not self.configured:
            raise RuntimeError(
                "Alertes e-mail activées mais SMTP_HOST ou destinataire manquant"
            )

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
            lines.append(
                "  Frais d'installation TTC : "
                f"{self._price(variant.installation_ttc)}"
            )
            lines.append(f"  {variant.page_url}")
            lines.append("")
        message.set_content("\n".join(lines))

        try:
            if self.use_ssl:
                smtp_context = smtplib.SMTP_SSL(
                    self.host, self.port, timeout=self.timeout
                )
            else:
                smtp_context = smtplib.SMTP(
                    self.host, self.port, timeout=self.timeout
                )
            with smtp_context as smtp:
                if self.use_tls and not self.use_ssl:
                    smtp.starttls()
                if self.user:
                    smtp.login(self.user, self.password)
                smtp.send_message(message)
            logger.info("Email sent")
        except (OSError, smtplib.SMTPException) as exc:
            raise RuntimeError(f"SMTP {self.host}:{self.port} : {exc}") from exc
