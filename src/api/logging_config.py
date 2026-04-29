"""
logging_config.py — Structured logging setup for AML Sentinel.

Configures the root logger with:
  - JSON-formatted log records (ELK / Datadog / Splunk compatible)
  - Console output with coloured human-readable format for development
  - File rotation (10 MB × 5 backups)
  - Correlation IDs propagated from request middleware

Usage
-----
Call configure_logging() once at application startup (main.py startup_event).

In request handlers, attach the correlation ID via:
    logger = logging.getLogger(__name__)
    logger.info("Screening complete", extra={"request_id": request_id, "user_id": user_id})
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from pathlib import Path


def configure_logging(log_level: str = "INFO", log_file: str = "logs/aml_system.log") -> None:
    """
    Set up structured application-wide logging.

    Parameters
    ----------
    log_level : str
        Root log level string, e.g. "INFO", "DEBUG", "WARNING".
    log_file : str
        Path to the rotating log file.  Parent directories are created
        automatically.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    # Ensure log directory exists
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    # ── Formatters ───────────────────────────────────────────────────────────

    # JSON formatter for file / centralized log aggregation
    json_formatter = _JSONFormatter(
        fmt=(
            '{"timestamp":"%(asctime)s","level":"%(levelname)s",'
            '"logger":"%(name)s","message":"%(message)s"'
            '%(json_extra)s}'
        ),
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    # Human-readable formatter for console (development)
    console_formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)-8s] %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    )

    # ── Handlers ─────────────────────────────────────────────────────────────

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(console_formatter)

    # Rotating file handler (JSON format)
    file_handler = logging.handlers.RotatingFileHandler(
        filename=str(log_path),
        maxBytes=10 * 1024 * 1024,   # 10 MB
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(json_formatter)

    # ── Root logger ──────────────────────────────────────────────────────────
    root = logging.getLogger()
    root.setLevel(level)

    # Remove existing handlers to avoid duplicate output
    root.handlers.clear()
    root.addHandler(console_handler)
    root.addHandler(file_handler)

    # Silence noisy third-party loggers
    for noisy in ("uvicorn.access", "httpx", "httpcore", "neo4j"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.getLogger(__name__).info(
        "Logging configured | level=%s | file=%s", log_level, log_file
    )


# ── Custom JSON formatter ─────────────────────────────────────────────────────

class _JSONFormatter(logging.Formatter):
    """
    Formatter that injects ``extra`` dict fields into the JSON body.

    Callers can pass structured data via:
        logger.info("msg", extra={"request_id": "abc", "user_id": "USR-001"})
    """

    # Fields that are standard LogRecord attributes (not extra data)
    _STANDARD_ATTRS = frozenset(
        logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()
        | {"message", "json_extra", "asctime"}
    )

    def format(self, record: logging.LogRecord) -> str:
        # Build the extra JSON fragment
        extras = {
            k: v
            for k, v in record.__dict__.items()
            if k not in self._STANDARD_ATTRS
        }
        if extras:
            import json
            extra_str = "," + ",".join(
                f'"{k}":{json.dumps(v)}' for k, v in extras.items()
            )
        else:
            extra_str = ""

        record.json_extra = extra_str
        return super().format(record)
