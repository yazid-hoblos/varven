from pathlib import Path

from app.services.inspection import inspect_delimited_file, summarize_schema


def test_inspects_tsv_header(tmp_path: Path):
    path = tmp_path / "patient.tsv"
    path.write_text("chrom\tpos\tgene\n1\t100\tBRCA1\n")
    result = inspect_delimited_file(path)
    assert result["delimiter"] == "\t"
    assert result["columns"] == ["chrom", "pos", "gene"]


def test_summarizes_schema_differences():
    result = summarize_schema([
        {"columns": ["chrom", "pos", "gene"]},
        {"columns": ["chrom", "pos", "symbol"]},
    ])
    assert result["common_columns"] == ["chrom", "pos"]
    assert result["all_columns"] == ["chrom", "gene", "pos", "symbol"]
    assert result["schema_count"] == 2
