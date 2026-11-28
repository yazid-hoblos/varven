from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import httpx

from ..config import (
    BACKEND_ROOT,
    CACHE_ROOT,
    CLINVAR_VARIANT_LIMIT,
    GENOME_BUILD,
    NCBI_API_KEY,
    NCBI_EMAIL,
    OMIM_API_KEY,
    OMIM_GENE_LIMIT,
    OMIM_PS_TSV,
    PROJECTS_ROOT,
)
from ..runtime import child_process_command


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def project_dir(project_id: str) -> Path:
    return PROJECTS_ROOT / project_id


def state_path(project_id: str) -> Path:
    return project_dir(project_id) / "enrichment.json"


def relationships_path(project_id: str) -> Path:
    return project_dir(project_id) / "metadata" / "relationships.csv"


def clinvar_path(project_id: str) -> Path:
    return project_dir(project_id) / "metadata" / "clinvar.csv"


def default_state(project_id: str) -> dict[str, Any]:
    return {
        "project_id": project_id,
        "status": "pending",
        "progress": 0,
        "stage": "Waiting to start",
        "error": None,
        "started_at": None,
        "updated_at": now(),
        "completed_at": None,
        "omim": {
            "status": "pending", "genes_total": 0, "genes_targeted": 0,
            "genes_processed": 0, "genes_cached": 0, "associations": 0, "error": None,
        },
        "clinvar": {
            "status": "pending", "variants_total": 0, "variants_targeted": 0,
            "variants_processed": 0, "variants_cached": 0, "annotated": 0, "error": None,
        },
        "configuration": {
            "omim_configured": bool(OMIM_API_KEY),
            "clinvar_configured": bool(NCBI_EMAIL and GENOME_BUILD in {"GRCh37", "GRCh38"}),
            "genome_build": GENOME_BUILD,
            "omim_gene_limit": OMIM_GENE_LIMIT,
            "clinvar_variant_limit": CLINVAR_VARIANT_LIMIT,
        },
    }


def read_state(project_id: str) -> dict[str, Any]:
    path = state_path(project_id)
    if not path.exists():
        return default_state(project_id)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_state(project_id)


def write_state(project_id: str, state: dict[str, Any]) -> None:
    path = state_path(project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = now()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
    temporary.replace(path)


def launch_enrichment(project_id: str) -> int:
    directory = project_dir(project_id)
    directory.mkdir(parents=True, exist_ok=True)
    log_handle = (directory / "enrichment.log").open("ab")
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(BACKEND_ROOT)
    command, working_directory = child_process_command("app.enrichment_worker", project_id)
    process = subprocess.Popen(
        command,
        cwd=working_directory,
        env=environment,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    log_handle.close()
    return process.pid


def _safe_key(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)[:180]


def _cache_read(group: str, key: str) -> dict | None:
    path = CACHE_ROOT / group / f"{_safe_key(key)}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _cache_write(group: str, key: str, value: dict) -> None:
    path = CACHE_ROOT / group / f"{_safe_key(key)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    temporary.replace(path)


def _request(client: httpx.Client, url: str, *, params: dict[str, Any]) -> httpx.Response:
    error: Exception | None = None
    for attempt in range(3):
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            return response
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            error = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
    raise RuntimeError(str(error) if error else "External request failed")


def load_series_titles() -> dict[str, str]:
    if not OMIM_PS_TSV or not OMIM_PS_TSV.is_file():
        return {}
    with OMIM_PS_TSV.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        return {
            (row.get("Phenotypic Series number") or "").strip():
            (row.get("Phenotypic Series Title") or "").strip()
            for row in reader
            if row.get("Phenotypic Series number")
        }


class OmimClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.client = httpx.Client(timeout=30, headers={"User-Agent": "VarVEn/0.1 local cohort explorer"})

    def close(self) -> None:
        self.client.close()

    def fetch_gene(self, gene: str) -> dict:
        search = _request(
            self.client,
            "https://api.omim.org/api/entry/search",
            params={"search": gene, "sort": "score", "limit": 1, "apiKey": self.api_key},
        )
        search_root = ET.fromstring(search.text)
        mim_node = search_root.find(".//mimNumber")
        title_node = search_root.find(".//preferredTitle")
        if mim_node is None or not mim_node.text:
            return {"gene": gene, "mim_number": "", "preferred_title": "", "associations": [], "fetched_at": now()}
        mim_number = mim_node.text.strip()
        entry = _request(
            self.client,
            "https://api.omim.org/api/entry",
            params={"mimNumber": mim_number, "include": "geneMap", "apiKey": self.api_key},
        )
        root = ET.fromstring(entry.text)
        associations: list[dict] = []
        for phenotype_map in root.findall(".//phenotypeMap"):
            def value(name: str) -> str:
                node = phenotype_map.find(name)
                return node.text.strip() if node is not None and node.text else ""
            disease = value("phenotype")
            if disease:
                associations.append({
                    "gene": gene,
                    "disease": disease,
                    "disease_mim": value("phenotypeMimNumber"),
                    "mapping_key": value("phenotypeMappingKey"),
                    "inheritance": value("phenotypeInheritance"),
                    "phenotypic_series": value("phenotypicSeriesNumber"),
                })
        return {
            "gene": gene,
            "mim_number": mim_number,
            "preferred_title": title_node.text.strip() if title_node is not None and title_node.text else "",
            "associations": associations,
            "fetched_at": now(),
        }


class ClinVarClient:
    def __init__(self, email: str, genome_build: str, api_key: str = ""):
        self.genome_build = genome_build
        self.common = {"tool": "varven", "email": email}
        if api_key:
            self.common["api_key"] = api_key
        self.client = httpx.Client(timeout=30, headers={"User-Agent": f"VarVEn/0.1 ({email})"})

    def close(self) -> None:
        self.client.close()

    def fetch_variant(self, variant: dict) -> dict:
        chromosome = str(variant["chromosome"]).removeprefix("chr").removeprefix("Chr")
        term = (
            f"{chromosome}[Chromosome] AND {variant['position']}[Position] AND "
            f"{variant['reference']}[Reference Allele] AND {variant['alternate']}[Alternate Allele] AND "
            f"{self.genome_build}[Assembly]"
        )
        search = _request(
            self.client,
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params={**self.common, "db": "clinvar", "term": term, "retmode": "json", "retmax": 1},
        ).json()
        identifiers = search.get("esearchresult", {}).get("idlist", [])
        if not identifiers:
            return {"variant_key": variant["variant_key"], "clinical_significance": "", "clinvar_id": "", "conditions": "", "review_status": "", "genome_build": self.genome_build, "fetched_at": now()}
        clinvar_id = identifiers[0]
        summary = _request(
            self.client,
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
            params={**self.common, "db": "clinvar", "id": clinvar_id, "retmode": "json"},
        ).json().get("result", {}).get(clinvar_id, {})
        significance = summary.get("clinical_significance", {})
        traits = summary.get("trait_set") or []
        conditions = "; ".join(filter(None, (item.get("trait_name", "") for item in traits if isinstance(item, dict))))
        return {
            "variant_key": variant["variant_key"],
            "clinical_significance": significance.get("description", "") if isinstance(significance, dict) else str(significance or ""),
            "clinvar_id": clinvar_id,
            "conditions": conditions,
            "review_status": significance.get("review_status", "") if isinstance(significance, dict) else "",
            "genome_build": self.genome_build,
            "fetched_at": now(),
        }


def write_relationships(project_id: str, annotations: list[dict], series_titles: dict[str, str]) -> int:
    path = relationships_path(project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["gene", "disease", "phenotype", "phenotypic_series", "disease_mim", "mapping_key", "inheritance", "source"]
    temporary = path.with_suffix(".tmp")
    count = 0
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        seen: set[tuple[str, str, str]] = set()
        for annotation in annotations:
            for association in annotation.get("associations", []):
                series_number = association.get("phenotypic_series", "")
                series = series_titles.get(series_number, series_number)
                key = (association["gene"], association["disease"], series)
                if key in seen:
                    continue
                seen.add(key)
                writer.writerow({
                    **association,
                    "phenotype": association["disease"],
                    "phenotypic_series": series,
                    "source": "OMIM",
                })
                count += 1
    temporary.replace(path)
    return count


def write_clinvar(project_id: str, annotations: list[dict]) -> int:
    path = clinvar_path(project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["variant_key", "clinical_significance", "clinvar_id", "conditions", "review_status", "genome_build", "fetched_at", "source"]
    temporary = path.with_suffix(".tmp")
    annotated = 0
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for annotation in annotations:
            row = {**annotation, "source": "ClinVar"}
            writer.writerow(row)
            if annotation.get("clinical_significance"):
                annotated += 1
    temporary.replace(path)
    return annotated


def update_manifest(project_id: str, state: dict[str, Any]) -> None:
    path = project_dir(project_id) / "manifest.json"
    if not path.exists():
        return
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    manifest["enrichment"] = {
        "status": state["status"],
        "updated_at": state["updated_at"],
        "omim": state["omim"],
        "clinvar": state["clinvar"],
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    temporary.replace(path)


def run_enrichment(project_id: str) -> dict[str, Any]:
    state = default_state(project_id)
    state.update({"status": "running", "started_at": now(), "stage": "Reading project variants"})
    write_state(project_id, state)
    database_path = project_dir(project_id) / "variants.duckdb"
    if not database_path.exists():
        raise FileNotFoundError("Project analytics database does not exist")
    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        gene_rows = connection.execute(
            """SELECT gene, COUNT(*) observations FROM variants
            WHERE gene IS NOT NULL AND gene <> '' GROUP BY gene
            ORDER BY observations DESC, gene"""
        ).fetchall()
        variant_rows = connection.execute(
            """SELECT variant_key, chromosome, position, reference, alternate,
                      COUNT(DISTINCT sample_id) samples
            FROM variants WHERE variant_key IS NOT NULL AND variant_key <> ''
            GROUP BY variant_key,chromosome,position,reference,alternate
            ORDER BY samples DESC, variant_key"""
        ).fetchall()
    finally:
        connection.close()

    gene_limit = len(gene_rows) if OMIM_GENE_LIMIT == 0 else min(OMIM_GENE_LIMIT, len(gene_rows))
    variant_limit = len(variant_rows) if CLINVAR_VARIANT_LIMIT == 0 else min(CLINVAR_VARIANT_LIMIT, len(variant_rows))
    state["omim"].update({"genes_total": len(gene_rows), "genes_targeted": gene_limit})
    state["clinvar"].update({"variants_total": len(variant_rows), "variants_targeted": variant_limit})

    if OMIM_API_KEY:
        state["stage"] = "OMIM gene–disease enrichment"
        state["omim"]["status"] = "running"
        write_state(project_id, state)
        annotations: list[dict] = []
        client = OmimClient(OMIM_API_KEY)
        try:
            for index, (gene, _) in enumerate(gene_rows[:gene_limit], start=1):
                cached = _cache_read("omim", gene)
                if cached is not None:
                    annotation = cached
                    state["omim"]["genes_cached"] += 1
                else:
                    annotation = client.fetch_gene(gene)
                    _cache_write("omim", gene, annotation)
                    time.sleep(1.05)
                annotations.append(annotation)
                state["omim"]["genes_processed"] = index
                state["progress"] = int((index / max(gene_limit, 1)) * 45)
                if index == 1 or index % 10 == 0 or index == gene_limit:
                    state["omim"]["associations"] = sum(len(item.get("associations", [])) for item in annotations)
                    write_relationships(project_id, annotations, load_series_titles())
                    write_state(project_id, state)
            state["omim"]["associations"] = write_relationships(project_id, annotations, load_series_titles())
            state["omim"]["status"] = "ready"
        except Exception as exc:
            state["omim"].update({"status": "failed", "error": str(exc)})
        finally:
            client.close()
    else:
        state["omim"].update({"status": "not_configured", "error": "Set OMIM_API_KEY to enable automatic disease enrichment"})
    write_state(project_id, state)

    if NCBI_EMAIL and GENOME_BUILD in {"GRCh37", "GRCh38"}:
        state["stage"] = "ClinVar variant enrichment"
        state["clinvar"]["status"] = "running"
        write_state(project_id, state)
        annotations = []
        client = ClinVarClient(NCBI_EMAIL, GENOME_BUILD, NCBI_API_KEY)
        delay = 0.12 if NCBI_API_KEY else 0.36
        try:
            for index, row in enumerate(variant_rows[:variant_limit], start=1):
                variant = dict(zip(["variant_key", "chromosome", "position", "reference", "alternate", "samples"], row))
                cache_key = f"{GENOME_BUILD}:{variant['variant_key']}"
                cached = _cache_read("clinvar", cache_key)
                if cached is not None:
                    annotation = cached
                    state["clinvar"]["variants_cached"] += 1
                else:
                    annotation = client.fetch_variant(variant)
                    _cache_write("clinvar", cache_key, annotation)
                    time.sleep(delay)
                annotations.append(annotation)
                state["clinvar"]["variants_processed"] = index
                state["progress"] = 45 + int((index / max(variant_limit, 1)) * 54)
                if index == 1 or index % 25 == 0 or index == variant_limit:
                    state["clinvar"]["annotated"] = write_clinvar(project_id, annotations)
                    write_state(project_id, state)
            state["clinvar"]["annotated"] = write_clinvar(project_id, annotations)
            state["clinvar"]["status"] = "ready"
        except Exception as exc:
            state["clinvar"].update({"status": "failed", "error": str(exc)})
        finally:
            client.close()
    else:
        state["clinvar"].update({"status": "not_configured", "error": "Set NCBI_EMAIL and VARVEN_GENOME_BUILD=GRCh37 or GRCh38 to enable automatic ClinVar enrichment"})

    statuses = {state["omim"]["status"], state["clinvar"]["status"]}
    if statuses == {"not_configured"}:
        state["status"] = "awaiting_configuration"
    elif "failed" in statuses:
        state["status"] = "partial" if "ready" in statuses else "failed"
    elif "not_configured" in statuses:
        state["status"] = "partial"
    else:
        state["status"] = "ready"
    state.update({"progress": 100, "stage": "Enrichment complete", "completed_at": now()})
    write_state(project_id, state)
    update_manifest(project_id, state)
    return state
