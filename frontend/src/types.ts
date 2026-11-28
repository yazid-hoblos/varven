export type ProjectStatus = "draft" | "mapping" | "configured" | "processing" | "ready" | "failed";

export interface Project {
  id: string;
  name: string;
  description: string;
  status: ProjectStatus;
  progress: number;
  current_stage: string | null;
  error: string | null;
  mapping: Record<string, string>;
  processing_options: ProcessingOptions;
  created_at: string;
  updated_at: string;
  row_count: number;
  sample_count: number;
  gene_count: number;
  variant_count: number;
  file_count: number;
}

export interface ProcessingOptions {
  target_genes?: string[];
  min_read_depth?: number | null;
  min_allele_balance?: number | null;
  zero_balance_hom_as_one?: boolean;
  deduplicate_sample_variants?: boolean;
  preserve_columns?: string[];
}

export interface ProjectFile {
  id?: number;
  display_name: string;
  path: string;
  size_bytes: number;
  delimiter: string;
  columns: string[];
}

export interface FileSummary {
  files: ProjectFile[];
  common_columns: string[];
  all_columns: string[];
  schema_count: number;
}

export interface Overview {
  project: Project;
  top_genes: { gene: string; count: number }[];
  zygosity: { label: string; count: number }[];
}

export interface Variant {
  sample_id: string;
  variant_key: string;
  gene: string | null;
  chromosome: string;
  position: string;
  reference: string;
  alternate: string;
  zygosity: string | null;
  allele_balance: string | null;
  read_depth: string | null;
  coding_hgvs: string | null;
  protein_hgvs: string | null;
  extra_annotations: string | null;
  clinical_significance: string | null;
}

export interface VariantPage {
  items: Variant[];
  total: number;
  page: number;
  page_size: number;
}

export interface NetworkData {
  kind: string;
  nodes: { id: string; label: string; kind: string; value: number; detail: string }[];
  edges: { source: string; target: string; weight: number; detail: string }[];
  layout: "columns" | "radial";
  source: "cohort" | "omim" | "external_annotation";
  description: string;
  requires_metadata: boolean;
}

export interface AnalyticsData {
  chromosomes: { chromosome: string; observations: number; variants: number; genes: number }[];
  sample_burden: { sample: string; observations: number; variants: number; genes: number }[];
  chromosome_genes: { chromosome: string; gene: string; observations: number }[];
  depth_histogram: { bucket: number; count: number }[];
  balance_histogram: { bucket: number; count: number }[];
  clinical_significance: { label: string; count: number }[];
}

export interface EnrichmentState {
  project_id: string;
  status: "pending" | "queued" | "running" | "ready" | "partial" | "failed" | "awaiting_configuration";
  progress: number;
  stage: string;
  error: string | null;
  updated_at: string;
  omim: {
    status: string;
    genes_total: number;
    genes_targeted: number;
    genes_processed: number;
    genes_cached: number;
    associations: number;
    error: string | null;
  };
  clinvar: {
    status: string;
    variants_total: number;
    variants_targeted: number;
    variants_processed: number;
    variants_cached: number;
    annotated: number;
    error: string | null;
  };
  configuration: {
    omim_configured: boolean;
    clinvar_configured: boolean;
    omim_gene_limit: number;
    clinvar_variant_limit: number;
  };
}

export interface GeographyData {
  source: "empty" | "uploaded";
  cities: { city: string; longitude: number; latitude: number; count: number; region: string; country: string }[];
  total: number;
}
