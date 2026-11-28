from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

from .config import AUTO_ENRICH, PROJECTS_ROOT
from .database import get_project, list_project_files, update_project
from .services.enrichment import launch_enrichment


FIELDS = [
    "chromosome", "position", "reference", "alternate", "gene", "zygosity",
    "allele_balance", "read_depth", "coding_hgvs", "protein_hgvs",
]
REQUIRED = {"chromosome", "position", "reference", "alternate", "gene"}


def quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def process_project(project_id: str, start_enrichment: bool = True) -> None:
    project = get_project(project_id)
    files = list_project_files(project_id)
    mapping = project["mapping"]
    options = project.get("processing_options") or {}
    missing = sorted(field for field in REQUIRED if not mapping.get(field))
    if missing:
        raise ValueError(f"Required mappings missing: {', '.join(missing)}")
    if not files:
        raise ValueError("No patient files have been attached to this project")

    project_dir = PROJECTS_ROOT / project_id
    project_dir.mkdir(parents=True, exist_ok=True)
    database_path = project_dir / "variants.duckdb"
    if database_path.exists():
        database_path.unlink()

    update_project(project_id, status="processing", progress=2, current_stage="Preparing database", error=None)
    connection = duckdb.connect(str(database_path))
    connection.execute(
        """
        CREATE TABLE variants (
            source_file VARCHAR,
            sample_id VARCHAR,
            chromosome VARCHAR,
            position VARCHAR,
            reference VARCHAR,
            alternate VARCHAR,
            gene VARCHAR,
            zygosity VARCHAR,
            allele_balance VARCHAR,
            read_depth VARCHAR,
            coding_hgvs VARCHAR,
            protein_hgvs VARCHAR,
            variant_key VARCHAR,
            extra_annotations VARCHAR
        )
        """
    )

    try:
        for index, item in enumerate(files, start=1):
            file_path = Path(item["path"])
            available = set(item["columns"])
            expressions: list[str] = []
            for field in FIELDS:
                source = mapping.get(field)
                if source and source in available:
                    expressions.append(f"CAST({quote_identifier(source)} AS VARCHAR) AS {field}")
                else:
                    expressions.append(f"NULL::VARCHAR AS {field}")

            preserved = [
                column for column in options.get("preserve_columns", [])
                if column in available and column not in set(mapping.values())
            ]
            if preserved:
                json_arguments = ", ".join(
                    f"{quote_literal(column)}, CAST({quote_identifier(column)} AS VARCHAR)"
                    for column in preserved
                )
                extra_expression = f"CAST(json_object({json_arguments}) AS VARCHAR)"
            else:
                extra_expression = "'{}'"

            select_fields = ",\n".join(expressions)
            source_name = quote_literal(item["display_name"])
            sample_id = quote_literal(file_path.stem)
            source_path = quote_literal(str(file_path))
            query = f"""
                INSERT INTO variants
                SELECT
                    {source_name} AS source_file,
                    {sample_id} AS sample_id,
                    normalized.* EXCLUDE (extra_annotations),
                    concat_ws(':', normalized.chromosome, normalized.position,
                              normalized.reference, normalized.alternate) AS variant_key,
                    normalized.extra_annotations
                FROM (
                    SELECT {select_fields}, {extra_expression} AS extra_annotations
                    FROM read_csv_auto({source_path}, header=true, all_varchar=true,
                                       ignore_errors=true, sample_size=20000)
                ) AS normalized
            """
            connection.execute(query)
            progress = 5 + int((index / len(files)) * 80)
            update_project(
                project_id,
                status="processing",
                progress=progress,
                current_stage=f"Importing {index} of {len(files)} files",
            )

        input_row_count = connection.execute("SELECT COUNT(*) FROM variants").fetchone()[0]
        filter_summary: dict[str, int] = {}

        def apply_delete(name: str, sql: str, parameters: list | None = None) -> None:
            before = connection.execute("SELECT COUNT(*) FROM variants").fetchone()[0]
            connection.execute(sql, parameters or [])
            after = connection.execute("SELECT COUNT(*) FROM variants").fetchone()[0]
            filter_summary[name] = before - after

        target_genes = [str(gene).strip().upper() for gene in options.get("target_genes", []) if str(gene).strip()]
        if target_genes:
            placeholders = ",".join("?" for _ in target_genes)
            apply_delete(
                "outside_target_genes",
                f"DELETE FROM variants WHERE upper(trim(COALESCE(gene, ''))) NOT IN ({placeholders})",
                target_genes,
            )

        if options.get("zero_balance_hom_as_one"):
            connection.execute(
                """
                UPDATE variants SET allele_balance='1'
                WHERE TRY_CAST(allele_balance AS DOUBLE)=0
                  AND lower(trim(COALESCE(zygosity,''))) IN
                      ('hom','homozygous','hem','hemizygous','1/1','1|1')
                """
            )

        if options.get("min_read_depth") is not None:
            apply_delete(
                "below_min_read_depth",
                "DELETE FROM variants WHERE TRY_CAST(read_depth AS DOUBLE) IS NULL OR TRY_CAST(read_depth AS DOUBLE) < ?",
                [float(options["min_read_depth"])],
            )

        if options.get("min_allele_balance") is not None:
            apply_delete(
                "below_min_allele_balance",
                """
                DELETE FROM variants
                WHERE TRY_CAST(allele_balance AS DOUBLE) IS NULL
                   OR CASE WHEN TRY_CAST(allele_balance AS DOUBLE) > 1
                           THEN TRY_CAST(allele_balance AS DOUBLE) / 100
                           ELSE TRY_CAST(allele_balance AS DOUBLE) END < ?
                """,
                [float(options["min_allele_balance"])],
            )

        if options.get("deduplicate_sample_variants"):
            before = connection.execute("SELECT COUNT(*) FROM variants").fetchone()[0]
            connection.execute(
                """
                CREATE TABLE variants_deduplicated AS
                SELECT * EXCLUDE (_row_number) FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY sample_id, variant_key ORDER BY source_file
                    ) AS _row_number
                    FROM variants
                ) WHERE _row_number=1
                """
            )
            connection.execute("DROP TABLE variants")
            connection.execute("ALTER TABLE variants_deduplicated RENAME TO variants")
            after = connection.execute("SELECT COUNT(*) FROM variants").fetchone()[0]
            filter_summary["duplicate_sample_variants"] = before - after

        connection.execute("CREATE INDEX idx_variants_gene ON variants(gene)")
        connection.execute("CREATE INDEX idx_variants_key ON variants(variant_key)")
        row_count, sample_count, gene_count, variant_count = connection.execute(
            """
            SELECT COUNT(*), COUNT(DISTINCT sample_id), COUNT(DISTINCT NULLIF(gene, '')),
                   COUNT(DISTINCT variant_key)
            FROM variants
            """
        ).fetchone()
        manifest = {
            "project_id": project_id,
            "mapping": mapping,
            "processing_options": options,
            "input_row_count": input_row_count,
            "filtered_row_count": input_row_count - row_count,
            "filter_summary": filter_summary,
            "files": [item["display_name"] for item in files],
            "row_count": row_count,
            "sample_count": sample_count,
            "gene_count": gene_count,
            "variant_count": variant_count,
        }
        (project_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
        update_project(
            project_id,
            status="ready",
            progress=100,
            current_stage="Ready",
            error=None,
            row_count=row_count,
            sample_count=sample_count,
            gene_count=gene_count,
            variant_count=variant_count,
        )
    finally:
        connection.close()
    if start_enrichment and AUTO_ENRICH:
        launch_enrichment(project_id)


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python -m app.worker PROJECT_ID", file=sys.stderr)
        return 2
    project_id = sys.argv[1]
    try:
        process_project(project_id)
        return 0
    except Exception as exc:
        update_project(project_id, status="failed", current_stage="Failed", error=str(exc))
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
