from __future__ import annotations

from pathlib import Path

import duckdb


def _rows(columns: list[str], values: list[tuple]) -> list[dict]:
    return [dict(zip(columns, row)) for row in values]


def build_analytics(database_path: Path) -> dict:
    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        chromosomes = _rows(
            ["chromosome", "observations", "variants", "genes"],
            connection.execute(
                """
                SELECT chromosome, COUNT(*) observations, COUNT(DISTINCT variant_key) variants,
                       COUNT(DISTINCT NULLIF(gene,'')) genes
                FROM variants WHERE chromosome IS NOT NULL AND chromosome <> ''
                GROUP BY chromosome
                ORDER BY TRY_CAST(REGEXP_REPLACE(chromosome, '[^0-9]', '', 'g') AS INTEGER) NULLS LAST,
                         chromosome
                """
            ).fetchall(),
        )
        sample_burden = _rows(
            ["sample", "observations", "variants", "genes"],
            connection.execute(
                """
                SELECT sample_id, COUNT(*) observations, COUNT(DISTINCT variant_key) variants,
                       COUNT(DISTINCT NULLIF(gene,'')) genes
                FROM variants GROUP BY sample_id ORDER BY observations DESC, sample_id LIMIT 30
                """
            ).fetchall(),
        )
        chromosome_genes = _rows(
            ["chromosome", "gene", "observations"],
            connection.execute(
                """
                WITH grouped AS (
                    SELECT chromosome, gene, COUNT(*) observations,
                           ROW_NUMBER() OVER (PARTITION BY chromosome ORDER BY COUNT(*) DESC, gene) rank
                    FROM variants WHERE chromosome IS NOT NULL AND chromosome <> ''
                      AND gene IS NOT NULL AND gene <> ''
                    GROUP BY chromosome, gene
                )
                SELECT chromosome,gene,observations FROM grouped WHERE rank <= 8
                ORDER BY TRY_CAST(REGEXP_REPLACE(chromosome, '[^0-9]', '', 'g') AS INTEGER) NULLS LAST,
                         chromosome, rank
                """
            ).fetchall(),
        )
        depth_histogram = _rows(
            ["bucket", "count"],
            connection.execute(
                """
                SELECT CAST(FLOOR(TRY_CAST(read_depth AS DOUBLE) / 10) * 10 AS INTEGER) bucket,
                       COUNT(*) count
                FROM variants WHERE TRY_CAST(read_depth AS DOUBLE) BETWEEN 0 AND 300
                GROUP BY bucket ORDER BY bucket
                """
            ).fetchall(),
        )
        balance_histogram = _rows(
            ["bucket", "count"],
            connection.execute(
                """
                WITH values AS (
                    SELECT CASE WHEN TRY_CAST(allele_balance AS DOUBLE) > 1
                                THEN TRY_CAST(allele_balance AS DOUBLE) / 100
                                ELSE TRY_CAST(allele_balance AS DOUBLE) END AS ab_value
                    FROM variants
                )
                SELECT ROUND(FLOOR(ab_value * 10) / 10, 1) bucket, COUNT(*) count
                FROM values WHERE ab_value BETWEEN 0 AND 1
                GROUP BY bucket ORDER BY bucket
                """
            ).fetchall(),
        )
    finally:
        connection.close()
    return {
        "chromosomes": chromosomes,
        "sample_burden": sample_burden,
        "chromosome_genes": chromosome_genes,
        "depth_histogram": depth_histogram,
        "balance_histogram": balance_histogram,
    }
