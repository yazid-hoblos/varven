from __future__ import annotations

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class PathImport(BaseModel):
    path: str
    recursive: bool = False


class ProcessingOptions(BaseModel):
    target_genes: list[str] = Field(default_factory=list, max_length=5000)
    min_read_depth: float | None = Field(default=None, ge=0)
    min_allele_balance: float | None = Field(default=None, ge=0, le=1)
    zero_balance_hom_as_one: bool = False
    deduplicate_sample_variants: bool = False
    preserve_columns: list[str] = Field(default_factory=list, max_length=200)


class MappingUpdate(BaseModel):
    mapping: dict[str, str]
    processing_options: ProcessingOptions = Field(default_factory=ProcessingOptions)


class ProcessStart(BaseModel):
    fetch_omim: bool = False
    fetch_clinvar: bool = False
