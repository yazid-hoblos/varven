# VarVEn

VarVEn is a local application for exploring annotated cohort variant tables. It uses FastAPI, React, SQLite, and DuckDB.

## Features

- Project-based CSV, TSV, and TXT import
- Interactive column mapping and optional filters
- Cohort summaries and searchable variant tables
- Gene, variant, patient, disease, and chromosome networks
- Optional OMIM and ClinVar enrichment
- Geography metadata and structured exports
- Windows and macOS desktop builds

VarVEn is a research tool and is not intended for clinical diagnosis.

## Input

Each table must contain chromosome, position, reference allele, alternate allele, and gene columns. Column names are mapped in the interface. Zygosity, allele balance, read depth, HGVS fields, and additional annotations are optional.

## Development

Requirements: Python 3.10+, Node.js 20+, and npm.

```bash
make install
make api
```

In another terminal:

```bash
make ui
```

Open `http://localhost:5173`.

For a single-port production build:

```bash
make run
```

Open `http://localhost:8000`.

## Docker

```bash
VARVIZ_DATASET_DIR=/path/to/tables docker compose up --build
```

The source directory is mounted read-only at `/datasets`. Application data is stored under `data/`.

## Optional enrichment

Copy `.env.example` to `.env` and configure the required values. OMIM requires `OMIM_API_KEY`. ClinVar requires `NCBI_EMAIL` and `VARVIZ_GENOME_BUILD` set to `GRCh37` or `GRCh38`.

## Tests

```bash
make test
```

## Desktop build

```bash
make desktop
make desktop-check
```

Desktop packages must be built on their target operating system. The GitHub Actions workflow builds Windows x64, macOS Intel, and macOS Apple Silicon packages.
