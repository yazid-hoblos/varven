import type { AnalyticsData, EnrichmentState, FileSummary, GeographyData, NetworkData, Overview, ProcessingOptions, Project, VariantPage } from "./types";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }));
    const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  projects: () => request<Project[]>("/api/projects"),
  project: (id: string) => request<Project>(`/api/projects/${id}`),
  createProject: (name: string, description: string) =>
    request<Project>("/api/projects", json("POST", { name, description })),
  deleteProject: (id: string) =>
    request<{ deleted: string; cleanup_warnings: string[] }>(`/api/projects/${id}`, { method: "DELETE" }),
  files: (id: string) => request<FileSummary>(`/api/projects/${id}/files`),
  importPath: (id: string, path: string, recursive: boolean) =>
    request<FileSummary>(`/api/projects/${id}/files/import-path`, json("POST", { path, recursive })),
  upload: (id: string, files: File[]) => {
    const body = new FormData();
    files.forEach((file) => body.append("files", file));
    return request<FileSummary>(`/api/projects/${id}/files/upload`, { method: "POST", body });
  },
  saveMapping: (id: string, mapping: Record<string, string>, processingOptions: ProcessingOptions) =>
    request<Project>(`/api/projects/${id}/mapping`, json("PUT", { mapping, processing_options: processingOptions })),
  process: (id: string) => request<Project>(`/api/projects/${id}/process`, json("POST", {})),
  overview: (id: string) => request<Overview>(`/api/projects/${id}/overview`),
  variants: (id: string, page: number, pageSize: number, search: string, filters: { gene?: string; chromosome?: string; zygosity?: string; clinicalSignificance?: string; minDepth?: string } = {}) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
      query: search,
      gene: filters.gene || "",
      chromosome: filters.chromosome || "",
      zygosity: filters.zygosity || "",
      clinical_significance: filters.clinicalSignificance || "",
    });
    if (filters.minDepth) params.set("min_depth", filters.minDepth);
    return request<VariantPage>(`/api/projects/${id}/variants?${params}`);
  },
  analytics: (id: string) => request<AnalyticsData>(`/api/projects/${id}/analytics`),
  network: (id: string, kind: string) => request<NetworkData>(`/api/projects/${id}/network?kind=${encodeURIComponent(kind)}`),
  enrichment: (id: string) => request<EnrichmentState>(`/api/projects/${id}/enrichment`),
  retryEnrichment: (id: string) => request<EnrichmentState>(`/api/projects/${id}/enrichment`, { method: "POST" }),
  geography: (id: string) => request<GeographyData>(`/api/projects/${id}/geography`),
  uploadGeography: (id: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<{ rows: number; geography: GeographyData }>(`/api/projects/${id}/metadata/geography`, { method: "POST", body });
  },
};
