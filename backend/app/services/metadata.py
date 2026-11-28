from __future__ import annotations

import csv
import io
from pathlib import Path


RELATIONSHIP_ALIASES = {
    "gene": {"gene", "gene_symbol", "symbol"},
    "disease": {"disease", "phenotype", "disease_name", "phenotype_name"},
    "phenotype": {"hpo", "hpo_term", "phenotype_term"},
    "phenotypic_series": {"phenotypic_series", "phenotypic_series_title", "series", "series_title"},
}

GEOGRAPHY_ALIASES = {
    "patient_id": {"patient_id", "patient", "sample_id", "sample"},
    "city": {"city", "place", "location"},
    "latitude": {"latitude", "lat"},
    "longitude": {"longitude", "lon", "lng"},
    "region": {"region", "governorate", "province"},
    "country": {"country", "nation"},
}


def _normalized(value: str) -> str:
    return "_".join(value.strip().lower().replace("-", " ").split())


def _parse(content: bytes) -> tuple[list[dict[str, str]], list[str]]:
    if len(content) > 20 * 1024 * 1024:
        raise ValueError("Metadata files are limited to 20 MB")
    text = content.decode("utf-8-sig", errors="strict")
    try:
        dialect = csv.Sniffer().sniff(text[:64_000], delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError("No header row was detected")
    return [dict(row) for row in reader], list(reader.fieldnames)


def _column_map(headers: list[str], aliases: dict[str, set[str]]) -> dict[str, str]:
    normalized = {_normalized(header): header for header in headers}
    return {
        canonical: next((normalized[alias] for alias in choices if alias in normalized), "")
        for canonical, choices in aliases.items()
    }


def normalize_relationships(content: bytes, destination: Path) -> dict:
    rows, headers = _parse(content)
    mapping = _column_map(headers, RELATIONSHIP_ALIASES)
    if not mapping["gene"] or not mapping["disease"]:
        raise ValueError("Relationship metadata requires gene and disease/phenotype columns")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["gene", "disease", "phenotype", "phenotypic_series"])
        writer.writeheader()
        written = 0
        for row in rows:
            gene = (row.get(mapping["gene"]) or "").strip()
            disease = (row.get(mapping["disease"]) or "").strip()
            if not gene or not disease:
                continue
            writer.writerow({
                "gene": gene,
                "disease": disease,
                "phenotype": (row.get(mapping["phenotype"]) or "").strip() if mapping["phenotype"] else "",
                "phenotypic_series": (row.get(mapping["phenotypic_series"]) or "").strip() if mapping["phenotypic_series"] else "",
            })
            written += 1
    if written == 0:
        destination.unlink(missing_ok=True)
        raise ValueError("No complete gene–disease relationships were found")
    return {"rows": written, "columns": list(mapping), "path": str(destination)}


def normalize_geography(content: bytes, destination: Path) -> dict:
    rows, headers = _parse(content)
    mapping = _column_map(headers, GEOGRAPHY_ALIASES)
    required = [field for field in ("patient_id", "city", "latitude", "longitude") if not mapping[field]]
    if required:
        raise ValueError(f"Geography metadata is missing: {', '.join(required)}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["patient_id", "city", "latitude", "longitude", "region", "country"])
        writer.writeheader()
        written = 0
        for row in rows:
            patient_id = (row.get(mapping["patient_id"]) or "").strip()
            city = (row.get(mapping["city"]) or "").strip()
            if not patient_id or not city:
                continue
            try:
                latitude = float((row.get(mapping["latitude"]) or "").strip())
                longitude = float((row.get(mapping["longitude"]) or "").strip())
            except ValueError:
                continue
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                continue
            writer.writerow({
                "patient_id": patient_id,
                "city": city,
                "latitude": latitude,
                "longitude": longitude,
                "region": (row.get(mapping["region"]) or "").strip() if mapping["region"] else "",
                "country": (row.get(mapping["country"]) or "").strip() if mapping["country"] else "",
            })
            written += 1
    if written == 0:
        destination.unlink(missing_ok=True)
        raise ValueError("No rows contained valid coordinates")
    return {"rows": written, "columns": list(mapping), "path": str(destination)}


def geography_data(path: Path) -> dict:
    if not path.exists():
        return {"source": "empty", "cities": [], "total": 0}
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    grouped: dict[tuple[str, str, str, str, str], int] = {}
    for row in rows:
        key = (row["city"], row["longitude"], row["latitude"], row["region"], row["country"])
        grouped[key] = grouped.get(key, 0) + 1
    cities = [
        {
            "city": city,
            "longitude": float(lon),
            "latitude": float(lat),
            "region": region,
            "country": country,
            "count": count,
        }
        for (city, lon, lat, region, country), count in grouped.items()
    ]
    cities.sort(key=lambda item: (-item["count"], item["city"]))
    return {"source": "uploaded", "cities": cities, "total": len(rows)}
