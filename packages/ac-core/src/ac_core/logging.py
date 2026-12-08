import logging
import re
import sys
from logging.handlers import TimedRotatingFileHandler

from .context import request_id_ctx

_SECRET_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9\-_\.]+|eyJ[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+)"
)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        return True


class RedactFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return _SECRET_RE.sub("***", super().format(record))


def setup_logging(name: str = "app", level: str = "INFO", file: str | None = None) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(level.upper())
    if getattr(logger, "_ac_configured", False):
        return logger
    fmt = RedactFormatter("%(asctime)s [%(levelname)s] [%(request_id)s] %(name)s: %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if file:
        handlers.append(TimedRotatingFileHandler(file, when="midnight", backupCount=14, encoding="utf-8"))
    for h in handlers:
        h.setFormatter(fmt)
        h.addFilter(RequestIdFilter())
        logger.addHandler(h)
    logger.propagate = False
    logger._ac_configured = True  # type: ignore[attr-defined]
    return logger
