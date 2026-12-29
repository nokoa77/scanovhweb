import logging
import os
from pathlib import Path

from .llm import LLMClient
from .manager import ScanManager
from .notifier import EmailNotifier
from .ovh import OVHClient
from .scheduler import ScanScheduler
from .storage import StateStore
from .timezone import get_timezone
from .web import ScanHTTPServer

logger = logging.getLogger(__name__)


def main() -> None:
    log_level = getattr(
        logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO
    )
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        timezone = get_timezone()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
    host = os.environ.get("SCANOVHWEB_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost"}:
        raise SystemExit(
            "SCANOVHWEB_HOST doit rester loopback (127.0.0.1 ou localhost)."
        )
    port = int(os.environ.get("SCANOVHWEB_PORT", "4001"))
    data_dir = Path(os.environ.get("DATA_DIR", "./data"))
    store = StateStore(data_dir / "state.json")
    notifier = EmailNotifier(os.environ, store=store)
    llm = LLMClient(os.environ)
    logger.info(
        "LLM configured provider=%s model=%s enabled=%s",
        llm.provider,
        llm.model,
        llm.enabled,
    )
    manager = ScanManager(store, OVHClient(), notifier, llm)
    username = os.environ.get("APP_USERNAME", "admin")
    password = os.environ.get("APP_PASSWORD", "NASC")
    server = ScanHTTPServer(
        (host, port), store, manager, notifier, llm, username, password
    )
    logger.info(
        "scanovhweb listening host=%s port=%s timezone=%s",
        host,
        port,
        timezone.key,
    )
    scheduler = ScanScheduler(manager, store, tz=timezone)

    if os.environ.get("SCANOVHWEB_SCHEDULER", "true").lower() not in {
        "0",
        "false",
        "no",
    }:
        scheduler.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        scheduler.stop()
        server.server_close()


if __name__ == "__main__":
    main()
