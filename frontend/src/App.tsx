import { FormEvent, useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  BarChart3,
  Check,
  ChevronRight,
  CircleDot,
  Database,
  Dna,
  FileSpreadsheet,
  FolderInput,
  GitFork,
  LayoutDashboard,
  LoaderCircle,
  Menu,
  MapPin,
  Plus,
  Search,
  Settings2,
  Table2,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { api } from "./api";
import type { FileSummary, ProcessingOptions, Project, ProjectStatus } from "./types";
import { AnalysisPanel, GeographyPanel, NetworkPanel } from "./visualizations";

const mappingFields = [
  { key: "chromosome", label: "Chromosome", required: true, aliases: ["chromosome", "chrom", "chr"] },
  { key: "position", label: "Position", required: true, aliases: ["position", "pos", "start"] },
  { key: "reference", label: "Reference allele", required: true, aliases: ["reference", "ref", "reference_allele"] },
  { key: "alternate", label: "Alternate allele", required: true, aliases: ["alternate", "alt", "alternative", "alternate_allele"] },
  { key: "gene", label: "Gene", required: true, aliases: ["gene", "gene_symbol", "symbol", "gene.refgene"] },
  { key: "zygosity", label: "Zygosity", required: false, aliases: ["zygosity", "genotype", "gt"] },
  { key: "allele_balance", label: "Allele balance", required: false, aliases: ["allele_balance", "ab", "vaf"] },
  { key: "read_depth", label: "Read depth", required: false, aliases: ["read_depth", "depth", "dp"] },
  { key: "coding_hgvs", label: "Coding HGVS", required: false, aliases: ["coding_hgvs", "hgvsc", "chgvs", "cdna"] },
  { key: "protein_hgvs", label: "Protein HGVS", required: false, aliases: ["protein_hgvs", "hgvsp", "phgvs", "protein_change"] },
] as const;

type Tab = "overview" | "analysis" | "variants" | "networks" | "geography" | "exports";

function formatNumber(value: number) {
  return new Intl.NumberFormat().format(value);
}

function formatBytes(value: number) {
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 ** 2).toFixed(1)} MB`;
}

function statusLabel(status: ProjectStatus) {
  return {
    draft: "Draft",
    mapping: "Needs mapping",
    configured: "Ready to run",
    processing: "Processing",
    ready: "Ready",
    failed: "Failed",
  }[status];
}

function StatusPill({ status }: { status: ProjectStatus }) {
  return <span className={`status-pill status-${status}`}><span />{statusLabel(status)}</span>;
}

function VarVEnMark({ className = "" }: { className?: string }) {
  return (
    <svg className={`varven-mark ${className}`} viewBox="0 0 64 64" role="img" aria-label="VarVEn DNA V mark">
      <g fill="none" strokeLinecap="round" strokeLinejoin="round">
        <path className="mark-backbone" d="M8 7L27.5 53.5Q32 63 36.5 53.5L56 7" />
        <path className="mark-inner" d="M18 7L32 43L46 7" />
        <path className="mark-bases" d="M11.5 15.5L21.2 15.2M15.4 25L24.7 24.5M19.5 34.5L28.2 33.5M23.7 44L31.2 42.5M52.5 15.5L42.8 15.2M48.6 25L39.3 24.5M44.5 34.5L35.8 33.5M40.3 44L32.8 42.5" />
      </g>
    </svg>
  );
}

function Logo() {
  return (
    <div className="brand">
      <div className="brand-mark"><VarVEnMark /></div>
      <div><strong>VarVEn</strong><span>COHORT ANALYTICS</span></div>
    </div>
  );
}

function ProjectChooser({ selectedId, onSelect, onNew, onDelete }: {
  selectedId?: string;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (project: Project) => void;
}) {
  const { data = [], isLoading } = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  return (
    <aside className="sidebar">
      <Logo />
      <button className="new-project" onClick={onNew}><Plus size={17} /> New project</button>
      <div className="side-label">WORKSPACES</div>
      <div className="project-list">
        {isLoading && <div className="side-empty"><LoaderCircle className="spin" size={18} /> Loading</div>}
        {!isLoading && data.length === 0 && <div className="side-empty">No projects yet</div>}
        {data.map((project) => (
          <div className="project-row" key={project.id}>
            <button
              className={`project-item ${selectedId === project.id ? "active" : ""}`}
              onClick={() => onSelect(project.id)}
            >
              <span className="project-icon"><Database size={16} /></span>
              <span className="project-copy"><strong>{project.name}</strong><small>{project.file_count} files · {statusLabel(project.status)}</small></span>
              <ChevronRight size={15} />
            </button>
            <button className="project-delete" onClick={() => onDelete(project)} aria-label={`Delete ${project.name}`} title="Delete project"><Trash2 size={15} /></button>
          </div>
        ))}
      </div>
    </aside>
  );
}

function DeleteProjectModal({ project, onClose, onDeleted }: { project: Project; onClose: () => void; onDeleted: (id: string) => void }) {
  const remove = useMutation({ mutationFn: () => api.deleteProject(project.id), onSuccess: () => onDeleted(project.id) });
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={() => !remove.isPending && onClose()}>
      <div className="modal delete-modal" role="alertdialog" aria-modal="true" aria-labelledby="delete-title" aria-describedby="delete-description" onMouseDown={(event) => event.stopPropagation()}>
        <button className="icon-button close" onClick={onClose} aria-label="Close" disabled={remove.isPending}><X /></button>
        <p className="eyebrow">DELETE WORKSPACE</p>
        <h2 id="delete-title">Delete {project.name}?</h2>
        <p id="delete-description">This removes the project configuration, uploaded copies, and generated results. Source files referenced from another folder will not be deleted.</p>
        {project.status === "processing" && <div className="error-box">This project is currently processing. Wait for it to finish before deleting it.</div>}
        {remove.error && <div className="error-box">{remove.error.message}</div>}
        <div className="modal-actions"><button className="secondary" onClick={onClose} disabled={remove.isPending}>Cancel</button><button className="danger" onClick={() => remove.mutate()} disabled={remove.isPending || project.status === "processing"}>{remove.isPending ? <LoaderCircle className="spin" /> : <Trash2 />} Delete project</button></div>
      </div>
    </div>
  );
}

function EmptyHome({ onNew }: { onNew: () => void }) {
  return (
    <main className="empty-home">
      <section className="hero-copy">
        <p className="eyebrow">COHORT VARIANT ANALYSIS</p>
        <h1>Explore annotated variant tables.</h1>
        <p className="lead">Import cohort files, map their columns, and review variants, genes, annotations, and networks.</p>
        <button className="primary large" onClick={onNew}><Plus size={19} /> Create your first project</button>
      </section>
      <aside className="hero-signature" aria-label="VarVEn analysis workflow">
        <div className="hero-mark"><VarVEnMark /></div>
        <div className="hero-label"><span>VarVEn</span><strong>Cohort variant analysis</strong></div>
        <dl>
          <div><dt>01</dt><dd>Map patient tables</dd></div>
          <div><dt>02</dt><dd>Normalize and enrich</dd></div>
          <div><dt>03</dt><dd>Explore results</dd></div>
        </dl>
      </aside>
      <div className="feature-row">
        <div><FolderInput /><strong>Reference in place</strong><span>Large datasets stay where they are.</span></div>
        <div><Settings2 /><strong>Explicit mapping</strong><span>See exactly how columns are interpreted.</span></div>
        <div><BarChart3 /><strong>Fast exploration</strong><span>DuckDB handles cohort-wide queries.</span></div>
      </div>
    </main>
  );
}

function NewProjectModal({ onClose, onCreated }: { onClose: () => void; onCreated: (project: Project) => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const create = useMutation({ mutationFn: () => api.createProject(name, description), onSuccess: onCreated });
  const submit = (event: FormEvent) => { event.preventDefault(); if (name.trim()) create.mutate(); };
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="new-title" onMouseDown={(e) => e.stopPropagation()}>
        <button className="icon-button close" onClick={onClose} aria-label="Close"><X /></button>
        <p className="eyebrow">NEW WORKSPACE</p>
        <h2 id="new-title">Create a project</h2>
        <p>Each project stores its file references, column mapping, and results.</p>
        <form onSubmit={submit}>
          <label>Project name<input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Cohort analysis" maxLength={120} /></label>
          <label>Description <span className="optional">optional</span><textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="A short note about this analysis" maxLength={500} /></label>
          {create.error && <div className="error-box">{create.error.message}</div>}
          <div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>Cancel</button><button className="primary" disabled={!name.trim() || create.isPending}>{create.isPending ? <LoaderCircle className="spin" /> : <Plus />} Create project</button></div>
        </form>
      </div>
    </div>
  );
}

function Stepper({ step }: { step: number }) {
  const labels = ["Import files", "Map columns", "Process", "Explore"];
  return <div className="stepper">{labels.map((label, index) => <div className={`step ${index + 1 === step ? "current" : ""} ${index + 1 < step ? "done" : ""}`} key={label}><span>{index + 1 < step ? <Check size={14} /> : index + 1}</span><strong>{label}</strong>{index < labels.length - 1 && <i />}</div>)}</div>;
}

function ProjectSetup({ project, refreshProject, onExplore }: { project: Project; refreshProject: () => void; onExplore: () => void }) {
  const queryClient = useQueryClient();
  const { data: summary, refetch: refreshFiles } = useQuery({ queryKey: ["files", project.id], queryFn: () => api.files(project.id) });
  const step = project.status === "draft" ? 1 : project.status === "mapping" ? 2 : project.status === "configured" ? 3 : project.status === "ready" ? 4 : 3;
  const changed = async () => { await Promise.all([refreshFiles(), queryClient.invalidateQueries({ queryKey: ["projects"] })]); refreshProject(); };

  return (
    <div className="setup-page">
      <div className="project-header compact">
        <div><p className="eyebrow">PROJECT SETUP</p><h1>{project.name}</h1><p>{project.description || "Configure the cohort pipeline, then explore the generated workspace."}</p></div>
        <StatusPill status={project.status} />
      </div>
      <Stepper step={step} />
      {step === 1 && <ImportStep project={project} onChanged={changed} />}
      {step === 2 && summary && <MappingStep project={project} summary={summary} onChanged={changed} />}
      {(step === 3 || project.status === "failed") && <ProcessStep project={project} refreshProject={refreshProject} />}
      {step === 4 && <div className="success-panel"><div><Check /></div><p className="eyebrow">PROCESSING COMPLETE</p><h2>Your cohort workspace is ready.</h2><p>{formatNumber(project.row_count)} rows from {formatNumber(project.sample_count)} samples are available to query.</p><button className="primary" onClick={onExplore}>Open workspace <ArrowRight /></button></div>}
    </div>
  );
}

function ImportStep({ project, onChanged }: { project: Project; onChanged: () => void }) {
  const [path, setPath] = useState("");
  const [recursive, setRecursive] = useState(false);
  const [dragging, setDragging] = useState(false);
  const importPath = useMutation({ mutationFn: () => api.importPath(project.id, path, recursive), onSuccess: onChanged });
  const upload = useMutation({ mutationFn: (files: File[]) => api.upload(project.id, files), onSuccess: onChanged });
  const choose = (files: FileList | null) => { if (files?.length) upload.mutate(Array.from(files)); };
  const error = importPath.error || upload.error;
  return (
    <section className="setup-card">
      <div className="section-heading"><div className="number-badge">01</div><div><p className="eyebrow">SOURCE DATA</p><h2>Bring in patient tables</h2><p>CSV, TSV, and TXT files with a header row are supported.</p></div></div>
      <div className="import-grid">
        <div className="import-option recommended">
          <span className="recommend-badge">RECOMMENDED FOR COHORTS</span>
          <FolderInput size={29} />
          <h3>Reference a mounted folder</h3>
          <p>Files stay in their original location. This is fastest for large cohorts and avoids duplicate patient data.</p>
          <label>Folder path<input value={path} onChange={(e) => setPath(e.target.value)} placeholder="/datasets/my-cohort" /></label>
          <label className="check-row"><input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} /> Include nested folders</label>
          <button className="primary full" onClick={() => importPath.mutate()} disabled={!path.trim() || importPath.isPending}>{importPath.isPending ? <LoaderCircle className="spin" /> : <FolderInput />} Inspect folder</button>
        </div>
        <div className="import-option">
          <Upload size={29} />
          <h3>Upload a small batch</h3>
          <p>Useful for a few files or a quick test. Uploaded copies are stored inside this VarVEn installation.</p>
          <label
            className={`drop-zone ${dragging ? "dragging" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); choose(e.dataTransfer.files); }}
          >
            {upload.isPending ? <LoaderCircle className="spin" /> : <FileSpreadsheet />}
            <strong>Drop files here</strong><span>or choose from your computer</span>
            <input type="file" accept=".csv,.tsv,.txt" multiple onChange={(e) => choose(e.target.files)} />
          </label>
        </div>
      </div>
      {error && <div className="error-box">{error.message}</div>}
      <div className="privacy-note"><CircleDot /> VarVEn records file paths and schema information. Source files are never modified.</div>
    </section>
  );
}

function suggestedMapping(columns: string[]) {
  const normalized = new Map(columns.map((column) => [column.toLowerCase().replace(/[\s-]+/g, "_"), column]));
  return Object.fromEntries(mappingFields.map((field) => [field.key, field.aliases.map((alias) => normalized.get(alias)).find(Boolean) || ""]));
}

function MappingStep({ project, summary, onChanged }: { project: Project; summary: FileSummary; onChanged: () => void }) {
  const [mapping, setMapping] = useState<Record<string, string>>(() => ({ ...suggestedMapping(summary.all_columns), ...project.mapping }));
  const existing = project.processing_options || {};
  const [targetGenes, setTargetGenes] = useState(() => (existing.target_genes || []).join("\n"));
  const [minDepth, setMinDepth] = useState(() => existing.min_read_depth == null ? "" : String(existing.min_read_depth));
  const [minBalance, setMinBalance] = useState(() => existing.min_allele_balance == null ? "" : String(existing.min_allele_balance));
  const [zeroAsOne, setZeroAsOne] = useState(Boolean(existing.zero_balance_hom_as_one));
  const [deduplicate, setDeduplicate] = useState(Boolean(existing.deduplicate_sample_variants));
  const [preserved, setPreserved] = useState<string[]>(existing.preserve_columns || []);
  const mappedColumns = new Set(Object.values(mapping).filter(Boolean));
  const additionalColumns = summary.all_columns.filter((column) => !mappedColumns.has(column));
  const processingOptions = (): ProcessingOptions => ({
    target_genes: targetGenes.split(/[\s,;]+/).map((gene) => gene.trim().toUpperCase()).filter(Boolean),
    min_read_depth: minDepth === "" ? null : Number(minDepth),
    min_allele_balance: minBalance === "" ? null : Number(minBalance),
    zero_balance_hom_as_one: zeroAsOne,
    deduplicate_sample_variants: deduplicate,
    preserve_columns: preserved.filter((column) => !mappedColumns.has(column)),
  });
  const save = useMutation({ mutationFn: () => api.saveMapping(project.id, mapping, processingOptions()), onSuccess: onChanged });
  const requiredComplete = mappingFields.filter((field) => field.required).every((field) => mapping[field.key]);
  return (
    <section className="setup-card wide">
      <div className="section-heading split"><div className="heading-group"><div className="number-badge">02</div><div><p className="eyebrow">SCHEMA</p><h2>Map source columns</h2><p>Review the suggestions before processing. Required fields are marked.</p></div></div><div className="schema-summary"><strong>{summary.files.length}</strong><span>files</span><strong>{summary.all_columns.length}</strong><span>columns</span><strong>{summary.schema_count}</strong><span>schema{summary.schema_count === 1 ? "" : "s"}</span></div></div>
      {summary.schema_count > 1 && <div className="warning-box">The files contain {summary.schema_count} distinct header layouts. Only columns present in each file will be imported from that file.</div>}
      <div className="mapping-table">
        <div className="mapping-head"><span>VarVEn FIELD</span><span>SOURCE COLUMN</span><span>STATUS</span></div>
        {mappingFields.map((field) => <div className="mapping-row" key={field.key}><div><strong>{field.label}</strong>{field.required ? <small className="required">REQUIRED</small> : <small>OPTIONAL</small>}</div><select value={mapping[field.key] || ""} onChange={(e) => setMapping({ ...mapping, [field.key]: e.target.value })}><option value="">Do not import</option>{summary.all_columns.map((column) => <option key={column}>{column}</option>)}</select><span className={mapping[field.key] ? "map-ok" : field.required ? "map-missing" : "map-optional"}>{mapping[field.key] ? <><Check /> Mapped</> : field.required ? "Missing" : "Skipped"}</span></div>)}
      </div>
      <section className="filter-config">
        <div className="filter-config-head"><div><p className="eyebrow">PROCESSING RULES</p><h3>Filter and retain intentionally</h3></div><span>Rules are stored in the manifest</span></div>
        <div className="filter-config-grid">
          <label className="target-genes">Target genes <span className="optional">optional</span><textarea value={targetGenes} onChange={(e) => setTargetGenes(e.target.value)} placeholder={"BRCA1\nBRCA2\nCFTR"} /><small>One symbol per line, or comma-separated. Leave empty to retain every gene.</small></label>
          <label>Minimum read depth<input type="number" min="0" step="1" value={minDepth} onChange={(e) => setMinDepth(e.target.value)} placeholder="No threshold" /><small>Rows with missing or lower DP are removed.</small></label>
          <label>Minimum allele balance<input type="number" min="0" max="1" step="0.01" value={minBalance} onChange={(e) => setMinBalance(e.target.value)} placeholder="No threshold" /><small>Accepts source values on either 0–1 or 0–100 scales.</small></label>
          <label className="preserve-columns">Preserve annotation columns <span className="optional">optional</span><select multiple size={6} value={preserved.filter((column) => additionalColumns.includes(column))} onChange={(e) => setPreserved(Array.from(e.target.selectedOptions, (option) => option.value))}>{additionalColumns.map((column) => <option key={column} value={column}>{column}</option>)}</select><small>Use Ctrl/Cmd to select multiple columns. Values are retained as JSON and included in exports.</small></label>
        </div>
        <div className="filter-checks"><label className="check-row"><input type="checkbox" checked={zeroAsOne} onChange={(e) => setZeroAsOne(e.target.checked)} /> Treat AB=0 as 1 for homozygous/hemizygous calls</label><label className="check-row"><input type="checkbox" checked={deduplicate} onChange={(e) => setDeduplicate(e.target.checked)} /> Keep one row per sample and genomic variant key</label></div>
      </section>
      <div className="file-preview"><div><FileSpreadsheet /><span><strong>{summary.files[0]?.display_name}</strong><small>{summary.files.length > 1 ? `and ${summary.files.length - 1} more files` : formatBytes(summary.files[0]?.size_bytes || 0)}</small></span></div><span>{summary.common_columns.length} shared columns</span></div>
      {save.error && <div className="error-box">{save.error.message}</div>}
      <div className="setup-actions"><span>{requiredComplete ? <><Check /> Required fields are mapped</> : "Map all required fields to continue"}</span><button className="primary" disabled={!requiredComplete || save.isPending} onClick={() => save.mutate()}>{save.isPending ? <LoaderCircle className="spin" /> : null} Save mapping <ArrowRight /></button></div>
    </section>
  );
}

function ProcessStep({ project, refreshProject }: { project: Project; refreshProject: () => void }) {
  const queryClient = useQueryClient();
  const process = useMutation({ mutationFn: () => api.process(project.id), onSuccess: () => { refreshProject(); queryClient.invalidateQueries({ queryKey: ["projects"] }); } });
  useEffect(() => {
    if (project.status !== "processing") return;
    const timer = window.setInterval(refreshProject, 1200);
    return () => window.clearInterval(timer);
  }, [project.status, refreshProject]);
  const processing = project.status === "processing";
  const options = project.processing_options || {};
  const activeRules = [
    options.target_genes?.length ? `${options.target_genes.length} target genes` : "All genes",
    options.min_read_depth != null ? `DP ≥ ${options.min_read_depth}` : "No DP threshold",
    options.min_allele_balance != null ? `AB ≥ ${options.min_allele_balance}` : "No AB threshold",
    options.deduplicate_sample_variants ? "Sample variants deduplicated" : null,
    options.preserve_columns?.length ? `${options.preserve_columns.length} extra annotations retained` : null,
  ].filter((rule): rule is string => Boolean(rule));
  return (
    <section className="process-card">
      <div className={`process-orb ${processing ? "active" : ""}`}>{processing ? <LoaderCircle className="spin" /> : <Activity />}</div>
      <p className="eyebrow">03 · BUILD WORKSPACE</p>
      <h2>{processing ? project.current_stage || "Processing cohort" : project.status === "failed" ? "Processing stopped" : "Ready to process"}</h2>
      <p>{processing ? "You can leave this page; the worker continues independently." : "VarVEn will normalize the mapped columns and build an indexed local analytics database."}</p>
      {!processing && <div className="active-rules">{activeRules.map((rule) => <span key={rule}>{rule}</span>)}</div>}
      {processing && <div className="progress-wrap"><div className="progress-meta"><span>{project.current_stage}</span><strong>{project.progress}%</strong></div><div className="progress-track"><span style={{ width: `${project.progress}%` }} /></div></div>}
      {project.status === "failed" && <div className="error-box">{project.error || "The worker failed. Check the project processing log for details."}</div>}
      {!processing && <><div className="process-details"><span><Database /> Indexed DuckDB workspace</span><span><Table2 /> Original source files stay untouched</span><span><Activity /> Isolated worker process</span></div><button className="primary large" onClick={() => process.mutate()} disabled={process.isPending}>{process.isPending ? <LoaderCircle className="spin" /> : <Activity />} {project.status === "failed" ? "Try again" : "Start processing"}</button></>}
      {process.error && <div className="error-box">{process.error.message}</div>}
    </section>
  );
}

function Workspace({ project, refreshProject, onBack }: { project: Project; refreshProject: () => void; onBack: () => void }) {
  const [tab, setTab] = useState<Tab>("overview");
  const tabs: { id: Tab; label: string; icon: typeof LayoutDashboard }[] = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "analysis", label: "Analysis", icon: BarChart3 },
    { id: "variants", label: "Variants", icon: Table2 },
    { id: "networks", label: "Networks", icon: GitFork },
    { id: "geography", label: "Geography", icon: MapPin },
    { id: "exports", label: "Exports", icon: Upload },
  ];
  return <div className="workspace"><header className="workspace-head"><button className="back-button" onClick={onBack}><ArrowLeft /> Projects</button><div><p className="eyebrow">COHORT WORKSPACE</p><h1>{project.name}</h1></div><StatusPill status={project.status} /></header><nav className="tabs" aria-label="Workspace sections">{tabs.map(({ id, label, icon: Icon }) => <button key={id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}><Icon />{label}</button>)}</nav>{tab === "overview" && <OverviewPanel project={project} refreshProject={refreshProject} onVariants={() => setTab("variants")} />}{tab === "analysis" && <AnalysisPanel project={project} />}{tab === "variants" && <VariantsPanel project={project} />}{tab === "networks" && <NetworkPanel project={project} />}{tab === "geography" && <GeographyPanel project={project} />}{tab === "exports" && <ExportsPanel project={project} />}</div>;
}

function MetricCard({ label, value, note, icon: Icon, tone }: { label: string; value: number; note: string; icon: typeof Database; tone: string }) {
  return <div className={`metric-card ${tone}`}><div className="metric-heading"><span>{label}</span><Icon /></div><strong>{formatNumber(value)}</strong><small>{note}</small></div>;
}

function EnrichmentStrip({ project }: { project: Project }) {
  const { data } = useQuery({ queryKey: ["enrichment", project.id], queryFn: () => api.enrichment(project.id), refetchInterval: (query) => ["running", "queued"].includes(query.state.data?.status || "") ? 1500 : false });
  if (!data) return null;
  const active = data.status === "running" || data.status === "queued";
  return <section className="enrichment-strip"><div className="enrichment-head"><span className={active ? "active" : ""}>{active ? <LoaderCircle className="spin" /> : <Activity />}</span><div><strong>Automatic knowledge enrichment</strong><small>{active ? `${data.stage} · ${data.progress}%` : `Status: ${data.status.replaceAll("_", " ")}`}</small></div></div><div className="enrichment-source"><span>OMIM</span><strong>{data.omim.status.replaceAll("_", " ")}</strong><small>{formatNumber(data.omim.associations)} associations · {formatNumber(data.omim.genes_processed)}/{formatNumber(data.omim.genes_targeted)} genes</small></div><div className="enrichment-source"><span>CLINVAR</span><strong>{data.clinvar.status.replaceAll("_", " ")}</strong><small>{formatNumber(data.clinvar.annotated)} classified · {formatNumber(data.clinvar.variants_processed)}/{formatNumber(data.clinvar.variants_targeted)} variants</small></div></section>;
}

function OverviewPanel({ project, onVariants }: { project: Project; refreshProject: () => void; onVariants: () => void }) {
  const { data, isLoading } = useQuery({ queryKey: ["overview", project.id], queryFn: () => api.overview(project.id) });
  if (isLoading || !data) return <div className="panel-loading"><LoaderCircle className="spin" /> Loading cohort overview</div>;
  const maxGene = Math.max(...data.top_genes.map((item) => item.count), 1);
  const totalZygosity = data.zygosity.reduce((sum, item) => sum + item.count, 0) || 1;
  return <div className="content"><div className="metric-grid"><MetricCard label="Patient files" value={project.sample_count} note="Distinct imported samples" icon={FileSpreadsheet} tone="teal" /><MetricCard label="Variant rows" value={project.row_count} note="Normalized observations" icon={Activity} tone="coral" /><MetricCard label="Unique variants" value={project.variant_count} note="Chromosome · position · alleles" icon={Dna} tone="blue" /><MetricCard label="Genes" value={project.gene_count} note="Distinct annotated symbols" icon={Database} tone="gold" /></div><EnrichmentStrip project={project} /><div className="overview-grid"><section className="data-card genes-card"><div className="card-title"><div><p className="eyebrow">DISTRIBUTION</p><h2>Most represented genes</h2></div><button className="text-button" onClick={onVariants}>View variants <ArrowRight /></button></div>{data.top_genes.length ? <div className="bar-chart">{data.top_genes.map((item, index) => <div className="bar-row" key={item.gene}><span className="bar-rank">{String(index + 1).padStart(2, "0")}</span><strong>{item.gene}</strong><div><i style={{ width: `${Math.max((item.count / maxGene) * 100, 2)}%` }} /></div><span>{formatNumber(item.count)}</span></div>)}</div> : <div className="no-data">No gene values were found in the mapped column.</div>}</section><section className="data-card"><div className="card-title"><div><p className="eyebrow">GENOTYPES</p><h2>Zygosity mix</h2></div></div>{data.zygosity.length ? <div className="donut-layout"><div className="donut" style={{ "--first": `${(data.zygosity[0].count / totalZygosity) * 100}%` } as React.CSSProperties}><div><strong>{formatNumber(totalZygosity)}</strong><span>calls</span></div></div><div className="legend">{data.zygosity.slice(0, 6).map((item, index) => <div key={item.label}><i className={`swatch swatch-${index}`} /><span>{item.label}</span><strong>{Math.round((item.count / totalZygosity) * 100)}%</strong></div>)}</div></div> : <div className="no-data">Zygosity was not mapped for this project.</div>}</section></div><section className="provenance-card"><div><CircleDot /><span><strong>Project record</strong><small>Updated {new Date(project.updated_at).toLocaleString()} · mapping stored with project</small></span></div><StatusPill status={project.status} /></section></div>;
}

function annotationSummary(value: string | null) {
  if (!value || value === "{}") return "—";
  try {
    const entries = Object.entries(JSON.parse(value) as Record<string, unknown>).filter(([, item]) => item != null && item !== "");
    return entries.length ? entries.map(([key, item]) => `${key}: ${String(item)}`).join(" · ") : "—";
  } catch {
    return value;
  }
}

function VariantsPanel({ project }: { project: Project }) {
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [draftFilters, setDraftFilters] = useState({ gene: "", chromosome: "", zygosity: "", clinicalSignificance: "", minDepth: "" });
  const [filters, setFilters] = useState(draftFilters);
  const pageSize = 50;
  const { data, isFetching } = useQuery({ queryKey: ["variants", project.id, page, search, filters], queryFn: () => api.variants(project.id, page, pageSize, search, filters), placeholderData: keepPreviousData });
  const pages = Math.max(Math.ceil((data?.total || 0) / pageSize), 1);
  const apply = (event: FormEvent) => { event.preventDefault(); setPage(1); setSearch(searchInput.trim()); setFilters({ ...draftFilters }); };
  const clear = () => { const empty = { gene: "", chromosome: "", zygosity: "", clinicalSignificance: "", minDepth: "" }; setSearchInput(""); setSearch(""); setDraftFilters(empty); setFilters(empty); setPage(1); };
  return <div className="content"><section className="variants-card"><div className="variants-toolbar"><div><p className="eyebrow">COHORT TABLE</p><h2>Variant observations</h2><span>{formatNumber(data?.total || 0)} matching rows</span></div><form className="search-box" onSubmit={apply}><Search /><input value={searchInput} onChange={(e) => setSearchInput(e.target.value)} placeholder="HGVS, ClinVar, or variant key" /><button>Search</button></form></div><form className="variant-filters" onSubmit={apply}><label>Gene<input value={draftFilters.gene} onChange={(e) => setDraftFilters({ ...draftFilters, gene: e.target.value })} placeholder="BRCA1" /></label><label>Chromosome<input value={draftFilters.chromosome} onChange={(e) => setDraftFilters({ ...draftFilters, chromosome: e.target.value })} placeholder="17" /></label><label>Zygosity<input value={draftFilters.zygosity} onChange={(e) => setDraftFilters({ ...draftFilters, zygosity: e.target.value })} placeholder="heterozygous" /></label><label>ClinVar<input value={draftFilters.clinicalSignificance} onChange={(e) => setDraftFilters({ ...draftFilters, clinicalSignificance: e.target.value })} placeholder="pathogenic" /></label><label>Minimum depth<input type="number" min="0" value={draftFilters.minDepth} onChange={(e) => setDraftFilters({ ...draftFilters, minDepth: e.target.value })} placeholder="20" /></label><div><button className="secondary" type="button" onClick={clear}>Clear</button><button className="primary">Apply filters</button></div></form><div className="table-scroll"><table><thead><tr><th>Sample</th><th>Gene</th><th>Variant</th><th>Genotype</th><th>Depth</th><th>Coding HGVS</th><th>Protein HGVS</th><th>Annotations</th><th>ClinVar</th></tr></thead><tbody>{isFetching && !data && <tr><td colSpan={9}><div className="panel-loading"><LoaderCircle className="spin" /> Loading</div></td></tr>}{data?.items.map((variant, index) => <tr key={`${variant.sample_id}-${variant.variant_key}-${index}`}><td className="sample-cell">{variant.sample_id}</td><td><span className="gene-chip">{variant.gene || "—"}</span></td><td><strong>{variant.chromosome}:{variant.position}</strong><small>{variant.reference} → {variant.alternate}</small></td><td>{variant.zygosity || "—"}</td><td>{variant.read_depth || "—"}</td><td>{variant.coding_hgvs || "—"}</td><td>{variant.protein_hgvs || "—"}</td><td><span className="annotation-json" title={annotationSummary(variant.extra_annotations)}>{annotationSummary(variant.extra_annotations)}</span></td><td>{variant.clinical_significance ? <span className="clinical-chip">{variant.clinical_significance}</span> : "—"}</td></tr>)}{data && data.items.length === 0 && <tr><td colSpan={9}><div className="no-data">No variants match these filters.</div></td></tr>}</tbody></table></div><div className="pagination"><span>Page {page} of {pages}</span><div><button aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}><ArrowLeft /></button><button aria-label="Next page" disabled={page >= pages} onClick={() => setPage((value) => value + 1)}><ArrowRight /></button></div></div></section></div>;
}

function ExportsPanel({ project }: { project: Project }) {
  const { data: enrichment } = useQuery({ queryKey: ["enrichment", project.id], queryFn: () => api.enrichment(project.id) });
  return <div className="exports-panel"><div className="planned-icon"><Upload /></div><p className="eyebrow">DATA PRODUCTS</p><h2>Export a traceable analysis handoff</h2><p>Downloads are generated from the indexed workspace. The manifest records the source filenames, semantic mapping, and cohort counts used for this run.</p><div className="export-grid"><a className="export-item" href={`/api/projects/${project.id}/exports/variants.csv`}><span><Table2 /></span><div><strong>Normalized variants</strong><small>CSV · includes available ClinVar classifications</small></div><ArrowRight /></a>{(enrichment?.omim.associations || 0) > 0 && <a className="export-item" href={`/api/projects/${project.id}/exports/relationships.csv`}><span><GitFork /></span><div><strong>OMIM relationships</strong><small>CSV · gene, disease, inheritance, and phenotypic series</small></div><ArrowRight /></a>}{(enrichment?.clinvar.variants_processed || 0) > 0 && <a className="export-item" href={`/api/projects/${project.id}/exports/clinvar.csv`}><span><Activity /></span><div><strong>ClinVar annotations</strong><small>CSV · significance, condition, and review status</small></div><ArrowRight /></a>}<a className="export-item" href={`/api/projects/${project.id}/exports/manifest.json`}><span><Settings2 /></span><div><strong>Processing manifest</strong><small>JSON · files, mapping, and result counts</small></div><ArrowRight /></a></div><div className="planned-rule"><span>PROVENANCE</span><strong>Keep the manifest and enrichment tables beside exported variants.</strong></div></div>;
}

export default function App() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | undefined>(() => localStorage.getItem("varven-project") || undefined);
  const [showNew, setShowNew] = useState(false);
  const [deletingProject, setDeletingProject] = useState<Project | null>(null);
  const [exploring, setExploring] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const { data: project, refetch } = useQuery({ queryKey: ["project", selectedId], queryFn: () => api.project(selectedId!), enabled: Boolean(selectedId), refetchInterval: (query) => query.state.data?.status === "processing" ? 1500 : false });
  useEffect(() => { if (selectedId) localStorage.setItem("varven-project", selectedId); else localStorage.removeItem("varven-project"); }, [selectedId]);
  useEffect(() => { if (project?.status !== "ready") setExploring(false); }, [project?.status]);
  const select = (id: string) => { setSelectedId(id); setExploring(false); setSidebarOpen(false); };
  const created = (createdProject: Project) => { queryClient.invalidateQueries({ queryKey: ["projects"] }); setShowNew(false); select(createdProject.id); };
  const deleted = (id: string) => {
    queryClient.removeQueries({ queryKey: ["project", id] });
    queryClient.invalidateQueries({ queryKey: ["projects"] });
    if (selectedId === id) setSelectedId(undefined);
    setExploring(false);
    setDeletingProject(null);
  };
  const showWorkspace = project?.status === "ready" && exploring;
  return <div className="app-shell"><button className="mobile-menu" onClick={() => setSidebarOpen(!sidebarOpen)} aria-label="Toggle projects"><Menu /></button><div className={sidebarOpen ? "sidebar-wrap open" : "sidebar-wrap"}><ProjectChooser selectedId={selectedId} onSelect={select} onNew={() => setShowNew(true)} onDelete={setDeletingProject} /></div><div className="main-area">{!selectedId && <EmptyHome onNew={() => setShowNew(true)} />}{selectedId && !project && <div className="panel-loading full-height"><LoaderCircle className="spin" /> Loading project</div>}{project && !showWorkspace && <ProjectSetup project={project} refreshProject={() => { refetch(); queryClient.invalidateQueries({ queryKey: ["projects"] }); }} onExplore={() => setExploring(true)} />}{project && showWorkspace && <Workspace project={project} refreshProject={() => refetch()} onBack={() => setExploring(false)} />}</div>{showNew && <NewProjectModal onClose={() => setShowNew(false)} onCreated={created} />}{deletingProject && <DeleteProjectModal project={deletingProject} onClose={() => setDeletingProject(null)} onDeleted={deleted} />}</div>;
}
