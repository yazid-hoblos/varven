from app.services.metadata import geography_data, normalize_geography, normalize_relationships
from app.services.networks import relationship_network


def test_relationship_columns_support_projection_networks(tmp_path):
    destination = tmp_path / "relationships.csv"
    content = (
        "Gene\tPhenotype\tPhenotypic Series Title\n"
        "GENE1\tDisease A\tSeries Alpha\n"
        "GENE1\tDisease B\tSeries Alpha\n"
        "GENE2\tDisease A\tSeries Beta\n"
    ).encode()
    result = normalize_relationships(content, destination)
    assert result["rows"] == 3

    disease = relationship_network("disease_disease", destination, 12)
    assert {node["label"] for node in disease["nodes"]} == {"Disease A", "Disease B"}
    assert disease["edges"][0]["weight"] == 1

    genes = relationship_network("gene_gene_phenotype", destination, 12)
    assert {node["label"] for node in genes["nodes"]} == {"GENE1", "GENE2"}
    assert genes["edges"][0]["detail"] == "1 shared diseases"

    tripartite = relationship_network("tripartite", destination, 12)
    assert {node["kind"] for node in tripartite["nodes"]} == {"gene", "disease", "series"}


def test_relationship_source_is_generic_when_not_from_omim(tmp_path):
    destination = tmp_path / "relationships.csv"
    destination.write_text(
        "gene,disease,phenotype,phenotypic_series,source\n"
        "GENE1,Disease A,Disease A,Series Alpha,external\n"
        "GENE2,Disease A,Disease A,Series Alpha,external\n",
        encoding="utf-8",
    )
    network = relationship_network("gene_gene_phenotype", destination, 12)
    assert network["source"] == "external_annotation"
    assert "Imported relationship annotations" in network["description"]


def test_geography_contract_accepts_global_coordinates(tmp_path):
    destination = tmp_path / "geography.csv"
    content = (
        "sample_id,city,lat,lon,region,country\n"
        "sample_a,Paris,48.86,2.35,Ile-de-France,France\n"
        "sample_b,Paris,48.86,2.35,Ile-de-France,France\n"
        "sample_c,Montreal,45.50,-73.57,Quebec,Canada\n"
    ).encode()
    result = normalize_geography(content, destination)
    assert result["rows"] == 3
    data = geography_data(destination)
    assert data["source"] == "uploaded"
    assert data["total"] == 3
    assert data["cities"][0]["city"] == "Paris"
    assert data["cities"][0]["count"] == 2


def test_geography_is_empty_when_metadata_is_absent(tmp_path):
    data = geography_data(tmp_path / "missing.csv")
    assert data == {"source": "empty", "cities": [], "total": 0}
