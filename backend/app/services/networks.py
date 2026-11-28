from __future__ import annotations

from pathlib import Path

import duckdb


NETWORK_KINDS = {
    "gene_variant",
    "gene_gene_cohort",
    "patient_patient",
    "chromosome_gene",
    "disease_disease",
    "gene_gene_phenotype",
    "tripartite",
}


def _node(identifier: str, label: str, kind: str, value: int, detail: str) -> dict:
    return {"id": identifier, "label": label, "kind": kind, "value": value, "detail": detail}


def _edge(source: str, target: str, weight: int, detail: str) -> dict:
    return {"source": source, "target": target, "weight": weight, "detail": detail}


def _response(kind: str, nodes: list[dict], edges: list[dict], *, layout: str, source: str,
              description: str, requires_metadata: bool = False) -> dict:
    return {
        "kind": kind,
        "nodes": nodes,
        "edges": edges,
        "layout": layout,
        "source": source,
        "description": description,
        "requires_metadata": requires_metadata,
    }


def _relationship_source(connection: duckdb.DuckDBPyConnection, relationship_path: Path) -> str:
    columns = {
        str(row[0]).lower()
        for row in connection.execute(
            "DESCRIBE SELECT * FROM read_csv_auto(?, header=true, all_varchar=true)",
            [str(relationship_path)],
        ).fetchall()
    }
    if "source" not in columns:
        return "external_annotation"
    values = {
        str(row[0]).strip().lower()
        for row in connection.execute(
            "SELECT DISTINCT source FROM read_csv_auto(?, header=true, all_varchar=true) WHERE source IS NOT NULL",
            [str(relationship_path)],
        ).fetchall()
    }
    if values == {"omim"}:
        return "omim"
    return "external_annotation"


def gene_variant(connection: duckdb.DuckDBPyConnection, limit: int) -> dict:
    gene_limit = max(3, min(limit, 15))
    top_genes = connection.execute(
        """
        SELECT gene, COUNT(*) AS observations, COUNT(DISTINCT sample_id) AS samples
        FROM variants WHERE gene IS NOT NULL AND gene <> ''
        GROUP BY gene ORDER BY observations DESC, gene LIMIT ?
        """,
        [gene_limit],
    ).fetchall()
    relationships = connection.execute(
        """
        WITH top_genes AS (
            SELECT gene FROM variants WHERE gene IS NOT NULL AND gene <> ''
            GROUP BY gene ORDER BY COUNT(*) DESC, gene LIMIT ?
        ), grouped AS (
            SELECT v.gene, v.variant_key, COUNT(*) AS observations,
                   COUNT(DISTINCT v.sample_id) AS samples
            FROM variants v INNER JOIN top_genes t ON t.gene = v.gene
            WHERE v.variant_key IS NOT NULL AND v.variant_key <> ''
            GROUP BY v.gene, v.variant_key
        ), ranked AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY gene ORDER BY observations DESC, variant_key
            ) AS rank FROM grouped
        )
        SELECT gene, variant_key, observations, samples
        FROM ranked WHERE rank <= 2 ORDER BY gene, rank
        """,
        [gene_limit],
    ).fetchall()
    nodes = [
        _node(f"gene:{gene}", gene, "gene", observations, f"{observations:,} observations · {samples:,} samples")
        for gene, observations, samples in top_genes
    ]
    seen: set[str] = set()
    edges: list[dict] = []
    for gene, variant_key, observations, samples in relationships:
        variant_id = f"variant:{variant_key}"
        if variant_id not in seen:
            parts = variant_key.split(":")
            label = f"{parts[0]}:{parts[1]} {parts[2]}>{parts[3]}" if len(parts) == 4 else variant_key
            nodes.append(_node(variant_id, label, "variant", observations, f"Observed in {samples:,} samples"))
            seen.add(variant_id)
        edges.append(_edge(f"gene:{gene}", variant_id, samples, f"{observations:,} observations · {samples:,} samples"))
    return _response(
        "gene_variant", nodes, edges, layout="columns", source="cohort",
        description="Genes connected to their most frequent observed variants.",
    )


def gene_gene_cohort(connection: duckdb.DuckDBPyConnection, limit: int) -> dict:
    rows = connection.execute(
        """
        WITH top AS (
            SELECT gene, COUNT(*) AS observations, COUNT(DISTINCT sample_id) AS sample_count
            FROM variants WHERE gene IS NOT NULL AND gene <> ''
            GROUP BY gene ORDER BY observations DESC, gene LIMIT ?
        ), sample_gene AS (
            SELECT DISTINCT v.sample_id, v.gene FROM variants v INNER JOIN top t USING (gene)
        )
        SELECT a.gene, b.gene, COUNT(*) AS shared_samples
        FROM sample_gene a INNER JOIN sample_gene b
          ON a.sample_id = b.sample_id AND a.gene < b.gene
        GROUP BY a.gene, b.gene ORDER BY shared_samples DESC, a.gene, b.gene LIMIT 80
        """,
        [max(3, min(limit, 18))],
    ).fetchall()
    stats = connection.execute(
        """
        SELECT gene, COUNT(*) AS observations, COUNT(DISTINCT sample_id) AS samples
        FROM variants WHERE gene IS NOT NULL AND gene <> ''
        GROUP BY gene ORDER BY observations DESC, gene LIMIT ?
        """,
        [max(3, min(limit, 18))],
    ).fetchall()
    nodes = [_node(f"gene:{g}", g, "gene", obs, f"{obs:,} observations · {samples:,} samples") for g, obs, samples in stats]
    edges = [_edge(f"gene:{a}", f"gene:{b}", shared, f"Shared by {shared:,} samples") for a, b, shared in rows]
    return _response(
        "gene_gene_cohort", nodes, edges, layout="radial", source="cohort",
        description="Gene–gene projection based on co-occurrence in the same patient files.",
    )


def patient_patient(connection: duckdb.DuckDBPyConnection, limit: int) -> dict:
    sample_limit = max(3, min(limit, 18))
    stats = connection.execute(
        """
        SELECT sample_id, COUNT(*) AS observations, COUNT(DISTINCT gene) AS genes
        FROM variants GROUP BY sample_id ORDER BY observations DESC, sample_id LIMIT ?
        """,
        [sample_limit],
    ).fetchall()
    pairs = connection.execute(
        """
        WITH top AS (
            SELECT sample_id FROM variants GROUP BY sample_id ORDER BY COUNT(*) DESC, sample_id LIMIT ?
        ), sample_gene AS (
            SELECT DISTINCT v.sample_id, v.gene FROM variants v INNER JOIN top t USING (sample_id)
            WHERE v.gene IS NOT NULL AND v.gene <> ''
        )
        SELECT a.sample_id, b.sample_id, COUNT(*) AS shared_genes
        FROM sample_gene a INNER JOIN sample_gene b
          ON a.gene = b.gene AND a.sample_id < b.sample_id
        GROUP BY a.sample_id, b.sample_id ORDER BY shared_genes DESC LIMIT 80
        """,
        [sample_limit],
    ).fetchall()
    nodes = [_node(f"patient:{s}", s, "patient", obs, f"{obs:,} observations · {genes:,} genes") for s, obs, genes in stats]
    edges = [_edge(f"patient:{a}", f"patient:{b}", shared, f"{shared:,} shared genes") for a, b, shared in pairs]
    return _response(
        "patient_patient", nodes, edges, layout="radial", source="cohort",
        description="Patient–patient similarity through shared observed genes.",
    )


def chromosome_gene(connection: duckdb.DuckDBPyConnection, limit: int) -> dict:
    rows = connection.execute(
        """
        WITH grouped AS (
            SELECT chromosome, gene, COUNT(*) AS observations,
                   ROW_NUMBER() OVER (PARTITION BY chromosome ORDER BY COUNT(*) DESC, gene) AS rank
            FROM variants
            WHERE chromosome IS NOT NULL AND chromosome <> '' AND gene IS NOT NULL AND gene <> ''
            GROUP BY chromosome, gene
        )
        SELECT chromosome, gene, observations FROM grouped WHERE rank <= 3
        ORDER BY TRY_CAST(REGEXP_REPLACE(chromosome, '[^0-9]', '', 'g') AS INTEGER) NULLS LAST, chromosome, rank
        LIMIT ?
        """,
        [max(9, min(limit * 3, 60))],
    ).fetchall()
    chromosome_values: dict[str, int] = {}
    gene_values: dict[str, int] = {}
    edges: list[dict] = []
    for chromosome, gene, observations in rows:
        chromosome_values[chromosome] = chromosome_values.get(chromosome, 0) + observations
        gene_values[gene] = gene_values.get(gene, 0) + observations
        edges.append(_edge(f"chromosome:{chromosome}", f"gene:{gene}", observations, f"{observations:,} observations"))
    nodes = [_node(f"chromosome:{c}", f"Chr {c}", "chromosome", value, f"{value:,} selected observations") for c, value in chromosome_values.items()]
    nodes.extend(_node(f"gene:{g}", g, "gene", value, f"{value:,} observations") for g, value in gene_values.items())
    return _response(
        "chromosome_gene", nodes, edges, layout="columns", source="cohort",
        description="Chromosomes connected to their most represented genes.",
    )


def relationship_network(kind: str, relationship_path: Path, limit: int) -> dict:
    if not relationship_path.exists():
        descriptions = {
            "disease_disease": "Diseases connected by shared genes.",
            "gene_gene_phenotype": "Genes connected by shared disease or phenotype annotations.",
            "tripartite": "Genes, diseases, and phenotypic series in one relationship graph.",
        }
        return _response(
            kind, [], [], layout="radial" if kind != "tripartite" else "columns",
            source="omim", description=descriptions[kind], requires_metadata=True,
        )
    connection = duckdb.connect()
    source_sql = "read_csv_auto(?, header=true, all_varchar=true)"
    bounded = max(4, min(limit, 24))
    try:
        annotation_source = _relationship_source(connection, relationship_path)
        source_description = "Imported relationship annotations." if annotation_source == "external_annotation" else "OMIM gene associations."
        if kind == "disease_disease":
            stats = connection.execute(
                f"""SELECT disease, COUNT(DISTINCT gene) genes FROM {source_sql}
                WHERE disease <> '' GROUP BY disease ORDER BY genes DESC, disease LIMIT ?""",
                [str(relationship_path), bounded],
            ).fetchall()
            pairs = connection.execute(
                f"""WITH top AS (
                    SELECT disease FROM {source_sql} WHERE disease <> ''
                    GROUP BY disease ORDER BY COUNT(DISTINCT gene) DESC, disease LIMIT ?
                ), pairs AS (
                    SELECT DISTINCT r.disease, r.gene FROM {source_sql} r INNER JOIN top t USING (disease)
                    WHERE gene <> ''
                )
                SELECT a.disease, b.disease, COUNT(*) shared
                FROM pairs a INNER JOIN pairs b ON a.gene=b.gene AND a.disease<b.disease
                GROUP BY a.disease,b.disease ORDER BY shared DESC LIMIT 80""",
                [str(relationship_path), bounded, str(relationship_path)],
            ).fetchall()
            nodes = [_node(f"disease:{d}", d, "disease", genes, f"{genes} associated genes") for d, genes in stats]
            edges = [_edge(f"disease:{a}", f"disease:{b}", shared, f"{shared} shared genes") for a, b, shared in pairs]
            return _response(kind, nodes, edges, layout="radial", source=annotation_source, description=f"Diseases connected by shared genes. {source_description}")

        if kind == "gene_gene_phenotype":
            stats = connection.execute(
                f"""SELECT gene, COUNT(DISTINCT disease) diseases FROM {source_sql}
                WHERE gene <> '' GROUP BY gene ORDER BY diseases DESC, gene LIMIT ?""",
                [str(relationship_path), bounded],
            ).fetchall()
            pairs = connection.execute(
                f"""WITH top AS (
                    SELECT gene FROM {source_sql} WHERE gene <> ''
                    GROUP BY gene ORDER BY COUNT(DISTINCT disease) DESC, gene LIMIT ?
                ), pairs AS (
                    SELECT DISTINCT r.gene, r.disease FROM {source_sql} r INNER JOIN top t USING (gene)
                    WHERE disease <> ''
                )
                SELECT a.gene,b.gene,COUNT(*) shared FROM pairs a INNER JOIN pairs b
                ON a.disease=b.disease AND a.gene<b.gene
                GROUP BY a.gene,b.gene ORDER BY shared DESC LIMIT 80""",
                [str(relationship_path), bounded, str(relationship_path)],
            ).fetchall()
            nodes = [_node(f"gene:{g}", g, "gene", diseases, f"{diseases} associated diseases") for g, diseases in stats]
            edges = [_edge(f"gene:{a}", f"gene:{b}", shared, f"{shared} shared diseases") for a, b, shared in pairs]
            return _response(kind, nodes, edges, layout="radial", source=annotation_source, description=f"Genes connected by shared disease or phenotype annotations. {source_description}")

        rows = connection.execute(
            f"""SELECT gene,disease,phenotypic_series FROM {source_sql}
            WHERE gene <> '' AND disease <> '' LIMIT ?""",
            [str(relationship_path), bounded * 4],
        ).fetchall()
    finally:
        connection.close()
    node_map: dict[str, dict] = {}
    edge_map: dict[tuple[str, str], dict] = {}
    for gene, disease, series in rows:
        gene_id, disease_id = f"gene:{gene}", f"disease:{disease}"
        node_map[gene_id] = _node(gene_id, gene, "gene", 1, "Gene")
        node_map[disease_id] = _node(disease_id, disease, "disease", 1, "Disease / phenotype")
        edge_map[(gene_id, disease_id)] = _edge(gene_id, disease_id, 1, "Gene–disease association")
        if series:
            series_id = f"series:{series}"
            node_map[series_id] = _node(series_id, series, "series", 1, "Phenotypic series")
            edge_map[(disease_id, series_id)] = _edge(disease_id, series_id, 1, "Disease–series association")
    return _response(
        kind, list(node_map.values()), list(edge_map.values()), layout="columns",
        source=annotation_source,
        description=f"Genes, diseases, and phenotypic series in one relationship graph. {source_description}",
    )


def build_network(database_path: Path, relationship_path: Path, kind: str, limit: int = 12) -> dict:
    if kind not in NETWORK_KINDS:
        raise ValueError(f"Unsupported network type: {kind}")
    if kind in {"disease_disease", "gene_gene_phenotype", "tripartite"}:
        return relationship_network(kind, relationship_path, limit)
    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        builders = {
            "gene_variant": gene_variant,
            "gene_gene_cohort": gene_gene_cohort,
            "patient_patient": patient_patient,
            "chromosome_gene": chromosome_gene,
        }
        return builders[kind](connection, limit)
    finally:
        connection.close()
