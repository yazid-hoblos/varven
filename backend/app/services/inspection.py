from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable


SUPPORTED_SUFFIXES = {".csv", ".tsv", ".txt"}


def discover_files(directory: Path, recursive: bool = False) -> list[Path]:
    iterator: Iterable[Path] = directory.rglob("*") if recursive else directory.glob("*")
    return sorted(
        path.resolve()
        for path in iterator
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )


def inspect_delimited_file(path: Path) -> dict:
    raw = path.read_bytes()[:128_000]
    text = raw.decode("utf-8-sig", errors="replace")
    fallback = "\t" if path.suffix.lower() in {".tsv", ".txt"} else ","
    try:
        dialect = csv.Sniffer().sniff(text, delimiters=",\t;|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = fallback

    first_line = text.splitlines()[0] if text.splitlines() else ""
    columns = next(csv.reader([first_line], delimiter=delimiter), [])
    columns = [column.strip().lstrip("\ufeff") for column in columns if column.strip()]
    if not columns:
        raise ValueError(f"No header columns detected in {path.name}")

    return {
        "display_name": path.name,
        "path": str(path),
        "size_bytes": path.stat().st_size,
        "delimiter": delimiter,
        "columns": columns,
    }


def summarize_schema(files: list[dict]) -> dict:
    if not files:
        return {"common_columns": [], "all_columns": [], "schema_count": 0}
    column_sets = [set(item["columns"]) for item in files]
    schemas = {tuple(item["columns"]) for item in files}
    return {
        "common_columns": sorted(set.intersection(*column_sets)),
        "all_columns": sorted(set.union(*column_sets)),
        "schema_count": len(schemas),
    }
