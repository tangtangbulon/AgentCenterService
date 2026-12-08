import logging
import os
from logging.handlers import TimedRotatingFileHandler

from .config import config


def setup_logging(log_file: str = config.LOG_FILE):
    logger = logging.getLogger("EduRAG")
    logger.setLevel(logging.INFO)
    if getattr(logger, "_edu_configured", False):
        return logger

    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    if log_file:
        log_dir = os.path.dirname(log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        file_handler = TimedRotatingFileHandler(
            log_file, when="midnight", backupCount=14, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    logger.propagate = False
    logger._edu_configured = True  # type: ignore[attr-defined]
    return logger


logger = setup_logging()
