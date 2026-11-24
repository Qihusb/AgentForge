import json
import logging
from datetime import datetime, timezone
from logging import FileHandler
from pathlib import Path
from uuid import uuid4


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if hasattr(record, "request_data"):
            data.update(record.request_data)
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False, default=str)


class PreservingFileHandler(FileHandler):
    """Rotate by size without deleting older log files (single process)."""

    def __init__(self, path: Path, max_bytes: int = 5 * 1024 * 1024):
        self.max_bytes = max_bytes
        super().__init__(path, encoding="utf-8")

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if self.stream and self.stream.tell() >= self.max_bytes:
                self.stream.close()
                self.stream = None
                path = Path(self.baseFilename)
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                path.rename(path.with_name(f"llm-{stamp}-{uuid4().hex}.jsonl"))
                self.stream = self._open()
            super().emit(record)
        except Exception:
            self.handleError(record)


def configure_logging(log_dir: str) -> None:
    """Attach one file handler to the LLM logger, retaining console propagation."""
    logger = logging.getLogger("backend.core.llm.client")
    path = Path(log_dir).resolve() / "llm.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    if any(getattr(handler, "baseFilename", None) == str(path) for handler in logger.handlers):
        return
    handler = PreservingFileHandler(path)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
