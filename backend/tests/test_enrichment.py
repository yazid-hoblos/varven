import csv
from pathlib import Path

import duckdb

from app.services import enrichment


def make_database(path: Path):
    connection = duckdb.connect(str(path))
    connection.execute(
        """
        CREATE TABLE variants AS SELECT * FROM (VALUES
          ('sample_1','1:100:A:G','GENE1','1','100','A','G'),
          ('sample_2','1:100:A:G','GENE1','1','100','A','G'),
          ('sample_2','2:200:C:T','GENE2','2','200','C','T')
        ) AS t(sample_id,variant_key,gene,chromosome,position,reference,alternate)
        """
    )
    connection.close()


class FakeOmimClient:
    def __init__(self, _key):
        pass

    def close(self):
        pass

    def fetch_gene(self, gene):
        return {
            "gene": gene,
            "mim_number": "100001",
            "preferred_title": gene,
            "fetched_at": "test",
            "associations": [{
                "gene": gene,
                "disease": f"Disease for {gene}",
                "disease_mim": "200001",
                "mapping_key": "3",
                "inheritance": "Autosomal dominant",
                "phenotypic_series": "PS100001",
            }],
        }


class FakeClinVarClient:
    def __init__(self, _email, genome_build, _key=""):
        self.genome_build = genome_build
        pass

    def close(self):
        pass

    def fetch_variant(self, variant):
        return {
            "variant_key": variant["variant_key"],
            "clinical_significance": "Pathogenic" if variant["variant_key"].startswith("1:") else "",
            "clinvar_id": "123",
            "conditions": "Example condition",
            "review_status": "criteria provided",
            "genome_build": self.genome_build,
            "fetched_at": "test",
        }


def test_automatic_enrichment_generates_project_annotations_and_cache(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    project = projects / "project-1"
    project.mkdir(parents=True)
    make_database(project / "variants.duckdb")

    monkeypatch.setattr(enrichment, "PROJECTS_ROOT", projects)
    monkeypatch.setattr(enrichment, "CACHE_ROOT", tmp_path / "cache")
    monkeypatch.setattr(enrichment, "OMIM_API_KEY", "configured")
    monkeypatch.setattr(enrichment, "NCBI_EMAIL", "maintainer@example.org")
    monkeypatch.setattr(enrichment, "GENOME_BUILD", "GRCh38")
    monkeypatch.setattr(enrichment, "OMIM_GENE_LIMIT", 10)
    monkeypatch.setattr(enrichment, "CLINVAR_VARIANT_LIMIT", 10)
    monkeypatch.setattr(enrichment, "OmimClient", FakeOmimClient)
    monkeypatch.setattr(enrichment, "ClinVarClient", FakeClinVarClient)
    monkeypatch.setattr(enrichment.time, "sleep", lambda _seconds: None)

    state = enrichment.run_enrichment("project-1")
    assert state["status"] == "ready"
    assert state["omim"]["associations"] == 2
    assert state["clinvar"]["annotated"] == 1
    assert enrichment.relationships_path("project-1").exists()
    assert enrichment.clinvar_path("project-1").exists()
    assert len(list((tmp_path / "cache" / "omim").glob("*.json"))) == 2
    assert len(list((tmp_path / "cache" / "clinvar").glob("*.json"))) == 2

    with enrichment.relationships_path("project-1").open() as handle:
        relationships = list(csv.DictReader(handle))
    assert {row["gene"] for row in relationships} == {"GENE1", "GENE2"}


def test_enrichment_waits_for_deployment_configuration(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    project = projects / "project-2"
    project.mkdir(parents=True)
    make_database(project / "variants.duckdb")
    monkeypatch.setattr(enrichment, "PROJECTS_ROOT", projects)
    monkeypatch.setattr(enrichment, "OMIM_API_KEY", "")
    monkeypatch.setattr(enrichment, "NCBI_EMAIL", "")
    monkeypatch.setattr(enrichment, "GENOME_BUILD", "")

    state = enrichment.run_enrichment("project-2")
    assert state["status"] == "awaiting_configuration"
    assert state["omim"]["status"] == "not_configured"
    assert state["clinvar"]["status"] == "not_configured"
