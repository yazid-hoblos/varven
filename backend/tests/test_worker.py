import json
from pathlib import Path

import duckdb
import pytest
from fastapi import HTTPException

from app import database, main, worker
from app.services.inspection import inspect_delimited_file


def test_delete_project_removes_only_managed_project_data(tmp_path: Path, monkeypatch):
    metadata_path = tmp_path / "metadata.sqlite3"
    project_root = tmp_path / "projects"
    upload_root = tmp_path / "uploads"
    monkeypatch.setattr(database, "DB_PATH", metadata_path)
    monkeypatch.setattr(main, "PROJECTS_ROOT", project_root)
    monkeypatch.setattr(main, "UPLOADS_ROOT", upload_root)
    database.init_db()

    source = tmp_path / "source.tsv"
    source.write_text("chrom\tpos\tref\talt\tgene\n1\t100\tA\tG\tGENE1\n")
    deleted_project = database.create_project("Delete me")
    retained_project = database.create_project("Keep me")
    database.replace_project_files(deleted_project["id"], [inspect_delimited_file(source)])
    (project_root / deleted_project["id"]).mkdir(parents=True)
    (project_root / deleted_project["id"] / "result.txt").write_text("generated")
    (upload_root / deleted_project["id"]).mkdir(parents=True)
    (upload_root / deleted_project["id"] / "copy.tsv").write_text("uploaded")

    result = main.projects_delete(deleted_project["id"])

    assert result == {"deleted": deleted_project["id"], "cleanup_warnings": []}
    assert source.exists()
    assert not (project_root / deleted_project["id"]).exists()
    assert not (upload_root / deleted_project["id"]).exists()
    assert database.get_project(retained_project["id"])["name"] == "Keep me"
    with pytest.raises(KeyError):
        database.get_project(deleted_project["id"])
    with pytest.raises(HTTPException) as error:
        main.projects_delete(deleted_project["id"])
    assert error.value.status_code == 404


def test_processes_multiple_patient_tables_into_isolated_duckdb(tmp_path: Path, monkeypatch):
    metadata_path = tmp_path / "metadata.sqlite3"
    project_root = tmp_path / "projects"
    monkeypatch.setattr(database, "DB_PATH", metadata_path)
    monkeypatch.setattr(worker, "PROJECTS_ROOT", project_root)
    monkeypatch.setattr(main, "PROJECTS_ROOT", project_root)
    database.init_db()

    headers = "Chr\tPos\tRef\tAlt\tGene\tGT\tDP\tHGVSc\n"
    first = tmp_path / "patient_001.tsv"
    second = tmp_path / "patient_002.tsv"
    first.write_text(headers + "1\t100\tA\tG\tGENE1\thet\t32\tc.100A>G\n")
    second.write_text(headers + "2\t200\tC\tT\tGENE2\thom\t48\tc.200C>T\n")

    project = database.create_project("Test cohort")
    database.replace_project_files(project["id"], [inspect_delimited_file(first), inspect_delimited_file(second)])
    database.set_mapping(project["id"], {
        "chromosome": "Chr",
        "position": "Pos",
        "reference": "Ref",
        "alternate": "Alt",
        "gene": "Gene",
        "zygosity": "GT",
        "read_depth": "DP",
        "coding_hgvs": "HGVSc",
    })

    worker.process_project(project["id"], start_enrichment=False)

    result = database.get_project(project["id"])
    assert result["status"] == "ready"
    assert result["row_count"] == 2
    assert result["sample_count"] == 2
    assert result["gene_count"] == 2
    assert result["variant_count"] == 2

    connection = duckdb.connect(str(project_root / project["id"] / "variants.duckdb"), read_only=True)
    rows = connection.execute("SELECT sample_id, gene, variant_key FROM variants ORDER BY sample_id").fetchall()
    connection.close()
    assert rows == [
        ("patient_001", "GENE1", "1:100:A:G"),
        ("patient_002", "GENE2", "2:200:C:T"),
    ]
    assert (project_root / project["id"] / "manifest.json").exists()

    network = main.project_network(project["id"], kind="gene_variant", limit=10)
    assert {node["kind"] for node in network["nodes"]} == {"gene", "variant"}
    assert len(network["edges"]) == 2

    chromosome_network = main.project_network(project["id"], kind="chromosome_gene", limit=10)
    assert {node["kind"] for node in chromosome_network["nodes"]} == {"chromosome", "gene"}

    metadata_dir = project_root / project["id"] / "metadata"
    metadata_dir.mkdir()
    (metadata_dir / "clinvar.csv").write_text(
        "variant_key,clinical_significance,clinvar_id,conditions,review_status,fetched_at,source\n"
        "1:100:A:G,Pathogenic,123,Example condition,criteria provided,test,ClinVar\n"
    )
    variants = main.project_variants(
        project["id"],
        page=1,
        page_size=50,
        query="",
        gene="",
        chromosome="",
        zygosity="",
        clinical_significance="",
        min_depth=None,
    )
    assert variants["items"][0]["clinical_significance"] == "Pathogenic"

    analytics = main.project_analytics(project["id"])
    assert len(analytics["chromosomes"]) == 2
    assert [item["bucket"] for item in analytics["depth_histogram"]] == [30, 40]
    assert analytics["clinical_significance"] == [{"label": "Pathogenic", "count": 1}]

    response = main.project_variants_export(project["id"])
    assert Path(response.path).exists()


def test_processing_rules_filter_deduplicate_and_preserve_annotations(tmp_path: Path, monkeypatch):
    metadata_path = tmp_path / "metadata.sqlite3"
    project_root = tmp_path / "projects"
    monkeypatch.setattr(database, "DB_PATH", metadata_path)
    monkeypatch.setattr(worker, "PROJECTS_ROOT", project_root)
    monkeypatch.setattr(main, "PROJECTS_ROOT", project_root)
    database.init_db()

    source = tmp_path / "patient_rules.tsv"
    source.write_text(
        "Chr\tPos\tRef\tAlt\tGene\tGT\tDP\tAB\tImpact\n"
        "1\t100\tA\tG\tGENE1\thet\t32\t30\tmissense\n"
        "1\t100\tA\tG\tGENE1\thet\t32\t30\tmissense\n"
        "1\t101\tC\tT\tGENE1\thom\t28\t0\tstop_gained\n"
        "1\t102\tG\tA\tGENE1\thet\t8\t0.5\tmissense\n"
        "2\t200\tC\tT\tGENE2\thet\t40\t0.5\tsplice\n"
    )
    project = database.create_project("Filtered cohort")
    database.replace_project_files(project["id"], [inspect_delimited_file(source)])
    database.set_mapping(
        project["id"],
        {
            "chromosome": "Chr",
            "position": "Pos",
            "reference": "Ref",
            "alternate": "Alt",
            "gene": "Gene",
            "zygosity": "GT",
            "read_depth": "DP",
            "allele_balance": "AB",
        },
        {
            "target_genes": ["GENE1"],
            "min_read_depth": 20,
            "min_allele_balance": 0.2,
            "zero_balance_hom_as_one": True,
            "deduplicate_sample_variants": True,
            "preserve_columns": ["Impact"],
        },
    )

    worker.process_project(project["id"], start_enrichment=False)

    connection = duckdb.connect(str(project_root / project["id"] / "variants.duckdb"), read_only=True)
    rows = connection.execute(
        "SELECT variant_key, allele_balance, extra_annotations FROM variants ORDER BY position"
    ).fetchall()
    connection.close()
    assert [(row[0], row[1]) for row in rows] == [("1:100:A:G", "30"), ("1:101:C:T", "1")]
    assert [json.loads(row[2]) for row in rows] == [
        {"Impact": "missense"},
        {"Impact": "stop_gained"},
    ]

    manifest = json.loads((project_root / project["id"] / "manifest.json").read_text())
    assert manifest["input_row_count"] == 5
    assert manifest["row_count"] == 2
    assert manifest["filter_summary"] == {
        "outside_target_genes": 1,
        "below_min_read_depth": 1,
        "below_min_allele_balance": 0,
        "duplicate_sample_variants": 1,
    }
