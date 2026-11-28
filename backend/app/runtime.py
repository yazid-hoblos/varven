from __future__ import annotations

import sys
from pathlib import Path

from .config import BACKEND_ROOT


WORKER_FLAGS = {
    "app.worker": "--worker",
    "app.enrichment_worker": "--enrichment-worker",
}


def child_process_command(module: str, project_id: str) -> tuple[list[str], Path | None]:
    """Return a worker command for source and PyInstaller desktop runtimes."""
    if getattr(sys, "frozen", False):
        try:
            flag = WORKER_FLAGS[module]
        except KeyError as exc:
            raise ValueError(f"Unsupported frozen worker module: {module}") from exc
        return [sys.executable, flag, project_id], None
    return [sys.executable, "-m", module, project_id], BACKEND_ROOT
