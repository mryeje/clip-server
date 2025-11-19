import logging
import os
from logging.handlers import RotatingFileHandler

def configure_logging(log_file: str = None, level: str = None):
    """
    Configure both console and rotating-file logging.

    Usage:
      from clip_server.logging_setup import configure_logging
      configure_logging()
    """
    # Allow env overrides
    log_file = log_file or os.environ.get("CLIP_SERVER_LOG_FILE", "server.log")
    level = (level or os.environ.get("CLIP_SERVER_LOG_LEVEL", "INFO")).upper()

    numeric_level = getattr(logging, level, logging.INFO)

    # Basic root logger config: clear existing handlers then add ours
    root = logging.getLogger()
    # remove existing handlers to avoid duplicate logs on reload
    for h in list(root.handlers):
        root.removeHandler(h)

    root.setLevel(numeric_level)

    # Console handler (stream)
    ch = logging.StreamHandler()
    ch.setLevel(numeric_level)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    ch.setFormatter(formatter)
    root.addHandler(ch)

    # Rotating file handler
    try:
        fh = RotatingFileHandler(log_file, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
        fh.setLevel(numeric_level)
        fh.setFormatter(formatter)
        root.addHandler(fh)
    except Exception:
        # If file handler cannot be created, keep console handler and log warning
        root.warning("Could not create file handler for log_file=%s", log_file)