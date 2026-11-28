from __future__ import annotations

import os
import sys
from pathlib import Path


if getattr(sys, "frozen", False):
    PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)).resolve()
    BACKEND_ROOT = PROJECT_ROOT
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[2]
    BACKEND_ROOT = PROJECT_ROOT / "backend"
DATA_ROOT = Path(os.environ.get("VARVEN_DATA_DIR", PROJECT_ROOT / "data")).resolve()
PROJECTS_ROOT = DATA_ROOT / "projects"
UPLOADS_ROOT = DATA_ROOT / "uploads"
CACHE_ROOT = DATA_ROOT / "cache"
DB_PATH = DATA_ROOT / "varven.sqlite3"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


def env_flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, "1" if default else "0").strip().lower() in {"1", "true", "yes", "on"}


AUTO_ENRICH = env_flag("VARVEN_AUTO_ENRICH", True)
OMIM_API_KEY = os.environ.get("OMIM_API_KEY", "").strip()
OMIM_GENE_LIMIT = max(0, int(os.environ.get("VARVEN_OMIM_GENE_LIMIT", "500")))
OMIM_PS_TSV = Path(os.environ["VARVEN_OMIM_PS_TSV"]).resolve() if os.environ.get("VARVEN_OMIM_PS_TSV") else None
NCBI_EMAIL = os.environ.get("NCBI_EMAIL", "").strip()
NCBI_API_KEY = os.environ.get("NCBI_API_KEY", "").strip()
GENOME_BUILD = os.environ.get("VARVEN_GENOME_BUILD", "").strip()
CLINVAR_VARIANT_LIMIT = max(0, int(os.environ.get("VARVEN_CLINVAR_VARIANT_LIMIT", "500")))


def ensure_data_directories() -> None:
    for directory in (DATA_ROOT, PROJECTS_ROOT, UPLOADS_ROOT, CACHE_ROOT):
        directory.mkdir(parents=True, exist_ok=True)


def allowed_input_roots() -> tuple[Path, ...]:
    configured = os.environ.get("VARVEN_ALLOWED_INPUT_ROOTS", "")
    roots = [Path(item).expanduser().resolve() for item in configured.split(os.pathsep) if item]
    roots.extend([DATA_ROOT, Path("/datasets")])
    unique: list[Path] = []
    for root in roots:
        if root not in unique:
            unique.append(root)
    return tuple(unique)


def path_is_allowed(path: Path) -> bool:
    if env_flag("VARVEN_DESKTOP_MODE"):
        return True
    resolved = path.expanduser().resolve()
    return any(resolved == root or root in resolved.parents for root in allowed_input_roots())
