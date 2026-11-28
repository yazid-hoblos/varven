from __future__ import annotations

import os
import shutil
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import duckdb
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import BACKEND_ROOT, FRONTEND_DIST, PROJECTS_ROOT, UPLOADS_ROOT, ensure_data_directories, path_is_allowed
from .database import (
    create_project,
    delete_project,
    get_project,
    init_db,
    list_project_files,
    list_projects,
    replace_project_files,
    set_mapping,
    update_project,
)
from .schemas import MappingUpdate, PathImport, ProcessStart, ProjectCreate
from .services.analytics import build_analytics
from .services.enrichment import default_state, launch_enrichment, read_state, write_state
from .services.inspection import discover_files, inspect_delimited_file, summarize_schema
from .services.metadata import geography_data, normalize_geography
from .services.networks import NETWORK_KINDS, build_network
from .runtime import child_process_command
from .worker import REQUIRED


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_data_directories()
    init_db()
    yield


app = FastAPI(
    title="VarVEn API",
    version="0.1.0",
    description="Local-first cohort variant exploration API",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def project_or_404(project_id: str) -> dict:
    try:
        return get_project(project_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Project not found") from exc


def project_database(project_id: str) -> Path:
    return PROJECTS_ROOT / project_id / "variants.duckdb"


def project_metadata(project_id: str, name: str) -> Path:
    return PROJECTS_ROOT / project_id / "metadata" / name


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "varven", "version": app.version}


@app.get("/api/projects")
def projects_index() -> list[dict]:
    return list_projects()


@app.post("/api/projects", status_code=201)
def projects_create(payload: ProjectCreate) -> dict:
    return create_project(payload.name, payload.description)


@app.get("/api/projects/{project_id}")
def projects_show(project_id: str) -> dict:
    return project_or_404(project_id)


def _project_storage_paths(project_id: str) -> tuple[Path, Path]:
    paths: list[Path] = []
    for root in (PROJECTS_ROOT, UPLOADS_ROOT):
        resolved_root = root.resolve()
        target = (root / project_id).resolve()
        if target.parent != resolved_root:
            raise HTTPException(status_code=400, detail="Invalid project identifier")
        paths.append(target)
    return paths[0], paths[1]


@app.delete("/api/projects/{project_id}")
def projects_delete(project_id: str) -> dict:
    project = project_or_404(project_id)
    if project["status"] == "processing":
        raise HTTPException(status_code=409, detail="Wait for processing to finish before deleting this project")
    storage_paths = _project_storage_paths(project_id)
    if not delete_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    cleanup_warnings: list[str] = []
    for path in storage_paths:
        try:
            if path.exists():
                shutil.rmtree(path)
        except OSError as exc:
            cleanup_warnings.append(f"Could not remove {path.name}: {exc}")
    return {"deleted": project_id, "cleanup_warnings": cleanup_warnings}


@app.get("/api/projects/{project_id}/files")
def project_files(project_id: str) -> dict:
    project_or_404(project_id)
    files = list_project_files(project_id)
    return {"files": files, **summarize_schema(files)}


@app.post("/api/projects/{project_id}/files/import-path")
def project_files_from_path(project_id: str, payload: PathImport) -> dict:
    project_or_404(project_id)
    directory = Path(payload.path).expanduser().resolve()
    if not path_is_allowed(directory):
        raise HTTPException(
            status_code=403,
            detail="Path is outside VARVIZ_ALLOWED_INPUT_ROOTS. Mount or explicitly allow the dataset directory.",
        )
    if not directory.is_dir():
        raise HTTPException(status_code=400, detail="The supplied path is not a readable directory")
    paths = discover_files(directory, recursive=payload.recursive)
    if not paths:
        raise HTTPException(status_code=400, detail="No CSV, TSV, or TXT files were found")
    if len(paths) > 5000:
        raise HTTPException(status_code=400, detail="More than 5,000 files found; narrow the import path")
    try:
        files = [inspect_delimited_file(path) for path in paths]
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    replace_project_files(project_id, files)
    update_project(project_id, status="mapping", progress=0, current_stage="Map columns", error=None)
    return {"files": files, **summarize_schema(files)}


@app.post("/api/projects/{project_id}/files/upload")
async def project_files_upload(
    project_id: str,
    files: Annotated[list[UploadFile], File(description="CSV or TSV patient tables")],
) -> dict:
    project_or_404(project_id)
    upload_dir = UPLOADS_ROOT / project_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    inspected: list[dict] = []
    for uploaded in files:
        filename = Path(uploaded.filename or "upload.tsv").name
        destination = upload_dir / filename
        with destination.open("wb") as target:
            while chunk := await uploaded.read(1024 * 1024):
                target.write(chunk)
        try:
            inspected.append(inspect_delimited_file(destination))
        except ValueError as exc:
            destination.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    replace_project_files(project_id, inspected)
    update_project(project_id, status="mapping", progress=0, current_stage="Map columns", error=None)
    return {"files": inspected, **summarize_schema(inspected)}


@app.put("/api/projects/{project_id}/mapping")
def project_mapping(project_id: str, payload: MappingUpdate) -> dict:
    project_or_404(project_id)
    files = list_project_files(project_id)
    available = set().union(*(set(item["columns"]) for item in files)) if files else set()
    invalid = {field: source for field, source in payload.mapping.items() if source and source not in available}
    invalid_preserved = sorted(set(payload.processing_options.preserve_columns) - available)
    if invalid:
        raise HTTPException(status_code=400, detail={"invalid_columns": invalid})
    if invalid_preserved:
        raise HTTPException(status_code=400, detail={"invalid_preserved_columns": invalid_preserved})
    missing = sorted(field for field in REQUIRED if not payload.mapping.get(field))
    if missing:
        raise HTTPException(status_code=400, detail={"missing_required": missing})
    options = payload.processing_options.model_dump()
    options["target_genes"] = sorted({gene.strip().upper() for gene in options["target_genes"] if gene.strip()})
    options["preserve_columns"] = sorted(set(options["preserve_columns"]))
    project = set_mapping(project_id, payload.mapping, options)
    return update_project(project_id, status="configured", current_stage="Ready to process", error=None)


@app.post("/api/projects/{project_id}/process", status_code=202)
def project_process(project_id: str, _: ProcessStart) -> dict:
    project = project_or_404(project_id)
    if project["status"] == "processing":
        raise HTTPException(status_code=409, detail="Project is already processing")
    if not project["mapping"]:
        raise HTTPException(status_code=400, detail="Column mapping must be saved first")
    if not list_project_files(project_id):
        raise HTTPException(status_code=400, detail="No files attached to this project")

    project_dir = PROJECTS_ROOT / project_id
    project_dir.mkdir(parents=True, exist_ok=True)
    log_path = project_dir / "processing.log"
    log_handle = log_path.open("ab")
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(BACKEND_ROOT)
    command, working_directory = child_process_command("app.worker", project_id)
    subprocess.Popen(
        command,
        cwd=working_directory,
        env=environment,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    log_handle.close()
    return update_project(project_id, status="processing", progress=1, current_stage="Starting worker", error=None)


@app.get("/api/projects/{project_id}/overview")
def project_overview(project_id: str) -> dict:
    project = project_or_404(project_id)
    database_path = project_database(project_id)
    top_genes: list[dict] = []
    zygosity: list[dict] = []
    if database_path.exists() and project["status"] == "ready":
        connection = duckdb.connect(str(database_path), read_only=True)
        try:
            top_genes = [
                {"gene": row[0], "count": row[1]}
                for row in connection.execute(
                    """
                    SELECT gene, COUNT(*) AS count FROM variants
                    WHERE gene IS NOT NULL AND gene <> ''
                    GROUP BY gene ORDER BY count DESC, gene LIMIT 12
                    """
                ).fetchall()
            ]
            zygosity = [
                {"label": row[0] or "Unknown", "count": row[1]}
                for row in connection.execute(
                    "SELECT zygosity, COUNT(*) FROM variants GROUP BY zygosity ORDER BY COUNT(*) DESC"
                ).fetchall()
            ]
        finally:
            connection.close()
    return {"project": project, "top_genes": top_genes, "zygosity": zygosity}


@app.get("/api/projects/{project_id}/variants")
def project_variants(
    project_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=10, le=250),
    query: str = Query(default="", max_length=120),
    gene: str = Query(default="", max_length=80),
    chromosome: str = Query(default="", max_length=20),
    zygosity: str = Query(default="", max_length=80),
    clinical_significance: str = Query(default="", max_length=120),
    min_depth: float | None = Query(default=None, ge=0),
) -> dict:
    project = project_or_404(project_id)
    database_path = project_database(project_id)
    if project["status"] != "ready" or not database_path.exists():
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    clinvar_file = project_metadata(project_id, "clinvar.csv")
    has_clinvar = clinvar_file.exists()
    probe = duckdb.connect(str(database_path), read_only=True)
    try:
        variant_columns = {row[1] for row in probe.execute("PRAGMA table_info('variants')").fetchall()}
    finally:
        probe.close()
    extras_select = "v.extra_annotations" if "extra_annotations" in variant_columns else "'{}' AS extra_annotations"
    if has_clinvar:
        clinvar_literal = "'" + str(clinvar_file).replace("'", "''") + "'"
        source = f"variants v LEFT JOIN read_csv_auto({clinvar_literal}, header=true, all_varchar=true) a ON v.variant_key = a.variant_key"
        significance_select = "COALESCE(a.clinical_significance, '') AS clinical_significance"
    else:
        source = "variants v"
        significance_select = "'' AS clinical_significance"

    clauses: list[str] = []
    parameters: list[object] = []
    if gene:
        clauses.append("lower(v.gene) = lower(?)")
        parameters.append(gene)
    if chromosome:
        clauses.append("lower(regexp_replace(v.chromosome, '^chr', '', 'i')) = lower(regexp_replace(?, '^chr', '', 'i'))")
        parameters.append(chromosome)
    if zygosity:
        clauses.append("v.zygosity ILIKE ?")
        parameters.append(f"%{zygosity}%")
    if min_depth is not None:
        clauses.append("TRY_CAST(v.read_depth AS DOUBLE) >= ?")
        parameters.append(min_depth)
    if clinical_significance:
        if has_clinvar:
            clauses.append("a.clinical_significance ILIKE ?")
            parameters.append(f"%{clinical_significance}%")
        else:
            clauses.append("1=0")
    if query:
        annotation_search = " OR a.clinical_significance ILIKE ?" if has_clinvar else ""
        clauses.append(f"(v.variant_key ILIKE ? OR v.coding_hgvs ILIKE ? OR v.protein_hgvs ILIKE ? OR v.gene ILIKE ?{annotation_search})")
        parameters.extend([f"%{query}%"] * (5 if has_clinvar else 4))
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    offset = (page - 1) * page_size
    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        total = connection.execute(f"SELECT COUNT(*) FROM {source}{where}", parameters).fetchone()[0]
        rows = connection.execute(
            f"""
            SELECT v.sample_id, v.variant_key, v.gene, v.chromosome, v.position, v.reference, v.alternate,
                   v.zygosity, v.allele_balance, v.read_depth, v.coding_hgvs, v.protein_hgvs,
                   {extras_select}, {significance_select}
            FROM {source}{where}
            ORDER BY v.gene NULLS LAST, v.chromosome, v.position
            LIMIT ? OFFSET ?
            """,
            [*parameters, page_size, offset],
        ).fetchall()
        columns = [description[0] for description in connection.description]
    finally:
        connection.close()
    return {
        "items": [dict(zip(columns, row)) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@app.get("/api/projects/{project_id}/analytics")
def project_analytics(project_id: str) -> dict:
    project = project_or_404(project_id)
    database_path = project_database(project_id)
    if project["status"] != "ready" or not database_path.exists():
        return {"chromosomes": [], "sample_burden": [], "chromosome_genes": [], "depth_histogram": [], "balance_histogram": [], "clinical_significance": []}
    result = build_analytics(database_path)
    annotation_file = project_metadata(project_id, "clinvar.csv")
    result["clinical_significance"] = []
    if annotation_file.exists():
        connection = duckdb.connect()
        try:
            result["clinical_significance"] = [
                {"label": row[0] or "Not classified", "count": row[1]}
                for row in connection.execute(
                    """SELECT clinical_significance, COUNT(*) FROM read_csv_auto(?, header=true, all_varchar=true)
                    WHERE clinical_significance IS NOT NULL AND clinical_significance <> ''
                    GROUP BY clinical_significance ORDER BY COUNT(*) DESC""",
                    [str(annotation_file)],
                ).fetchall()
            ]
        finally:
            connection.close()
    return result


@app.get("/api/projects/{project_id}/network")
def project_network(
    project_id: str,
    kind: str = Query(default="gene_variant"),
    limit: int = Query(default=12, ge=3, le=24),
) -> dict:
    project = project_or_404(project_id)
    if kind not in NETWORK_KINDS:
        raise HTTPException(status_code=400, detail=f"Unsupported network type: {kind}")
    database_path = project_database(project_id)
    if project["status"] != "ready" or not database_path.exists():
        return {"kind": kind, "nodes": [], "edges": [], "layout": "radial", "source": "cohort", "description": "Project is not processed", "requires_metadata": False}
    try:
        return build_network(database_path, project_metadata(project_id, "relationships.csv"), kind, limit)
    except (duckdb.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/enrichment")
def project_enrichment(project_id: str) -> dict:
    project_or_404(project_id)
    return read_state(project_id)


@app.post("/api/projects/{project_id}/enrichment", status_code=202)
def project_enrichment_retry(project_id: str) -> dict:
    project = project_or_404(project_id)
    if project["status"] != "ready" or not project_database(project_id).exists():
        raise HTTPException(status_code=409, detail="Process the project before starting enrichment")
    current = read_state(project_id)
    if current["status"] == "running":
        raise HTTPException(status_code=409, detail="Enrichment is already running")
    queued = default_state(project_id)
    queued.update({"status": "queued", "stage": "Starting enrichment worker"})
    write_state(project_id, queued)
    launch_enrichment(project_id)
    return queued


@app.get("/api/projects/{project_id}/geography")
def project_geography(project_id: str) -> dict:
    project_or_404(project_id)
    return geography_data(project_metadata(project_id, "geography.csv"))


@app.post("/api/projects/{project_id}/metadata/geography")
async def project_geography_metadata(
    project_id: str,
    file: Annotated[UploadFile, File(description="De-identified patient geography CSV or TSV")],
) -> dict:
    project_or_404(project_id)
    content = await file.read()
    try:
        result = normalize_geography(content, project_metadata(project_id, "geography.csv"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**result, "geography": geography_data(project_metadata(project_id, "geography.csv"))}


@app.get("/api/projects/{project_id}/exports/variants.csv")
def project_variants_export(project_id: str):
    project = project_or_404(project_id)
    database_path = project_database(project_id)
    if project["status"] != "ready" or not database_path.exists():
        raise HTTPException(status_code=409, detail="Process the project before exporting variants")
    export_dir = PROJECTS_ROOT / project_id / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    export_path = export_dir / "variants.csv"
    export_path.unlink(missing_ok=True)
    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        annotation_file = project_metadata(project_id, "clinvar.csv")
        if annotation_file.exists():
            annotation_literal = "'" + str(annotation_file).replace("'", "''") + "'"
            export_literal = "'" + str(export_path).replace("'", "''") + "'"
            connection.execute(
                f"""COPY (
                    SELECT v.*, COALESCE(a.clinical_significance,'') clinical_significance,
                           COALESCE(a.clinvar_id,'') clinvar_id,
                           COALESCE(a.conditions,'') clinvar_conditions,
                           COALESCE(a.review_status,'') clinvar_review_status
                    FROM variants v LEFT JOIN read_csv_auto({annotation_literal}, header=true, all_varchar=true) a
                    ON v.variant_key=a.variant_key ORDER BY v.sample_id,v.chromosome,v.position
                ) TO {export_literal} (HEADER, DELIMITER ',')"""
            )
        else:
            connection.execute(
                "COPY (SELECT * FROM variants ORDER BY sample_id, chromosome, position) TO ? (HEADER, DELIMITER ',')",
                [str(export_path)],
            )
    finally:
        connection.close()
    return FileResponse(export_path, media_type="text/csv", filename=f"{project['name']}-variants.csv")


@app.get("/api/projects/{project_id}/exports/relationships.csv")
def project_relationships_export(project_id: str):
    project = project_or_404(project_id)
    path = project_metadata(project_id, "relationships.csv")
    if not path.exists():
        raise HTTPException(status_code=404, detail="OMIM relationships are not available for this project")
    return FileResponse(path, media_type="text/csv", filename=f"{project['name']}-omim-relationships.csv")


@app.get("/api/projects/{project_id}/exports/clinvar.csv")
def project_clinvar_export(project_id: str):
    project = project_or_404(project_id)
    path = project_metadata(project_id, "clinvar.csv")
    if not path.exists():
        raise HTTPException(status_code=404, detail="ClinVar annotations are not available for this project")
    return FileResponse(path, media_type="text/csv", filename=f"{project['name']}-clinvar.csv")


@app.get("/api/projects/{project_id}/exports/manifest.json")
def project_manifest_export(project_id: str):
    project = project_or_404(project_id)
    manifest_path = PROJECTS_ROOT / project_id / "manifest.json"
    if project["status"] != "ready" or not manifest_path.exists():
        raise HTTPException(status_code=409, detail="Process the project before exporting its manifest")
    return FileResponse(manifest_path, media_type="application/json", filename=f"{project['name']}-manifest.json")


if FRONTEND_DIST.exists():
    assets = FRONTEND_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        candidate = FRONTEND_DIST / path
        if path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
