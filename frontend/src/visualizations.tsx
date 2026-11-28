import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Check,
  CircleDot,
  Database,
  Dna,
  GitFork,
  Layers3,
  LoaderCircle,
  MapPin,
  Network,
  Search,
  Upload,
  Users,
} from "lucide-react";
import { api } from "./api";
import type { AnalyticsData, GeographyData, NetworkData, Project } from "./types";

const fmt = (value: number) => new Intl.NumberFormat().format(value);
const colors = ["#0a7d77", "#e96d55", "#d49a36", "#467e9c", "#8067a9", "#4f8b5d", "#ba6f8d", "#507a76"];

function polar(cx: number, cy: number, radius: number, angle: number) {
  const radians = ((angle - 90) * Math.PI) / 180;
  return { x: cx + radius * Math.cos(radians), y: cy + radius * Math.sin(radians) };
}

function ringPath(startAngle: number, endAngle: number, inner: number, outer: number) {
  const startOuter = polar(210, 210, outer, endAngle);
  const endOuter = polar(210, 210, outer, startAngle);
  const startInner = polar(210, 210, inner, startAngle);
  const endInner = polar(210, 210, inner, endAngle);
  const large = endAngle - startAngle > 180 ? 1 : 0;
  return `M ${startOuter.x} ${startOuter.y} A ${outer} ${outer} 0 ${large} 0 ${endOuter.x} ${endOuter.y} L ${startInner.x} ${startInner.y} A ${inner} ${inner} 0 ${large} 1 ${endInner.x} ${endInner.y} Z`;
}

function Sunburst({ data }: { data: AnalyticsData["chromosome_genes"] }) {
  const segments = useMemo(() => {
    const grouped = new Map<string, AnalyticsData["chromosome_genes"]>();
    data.forEach((row) => grouped.set(row.chromosome, [...(grouped.get(row.chromosome) || []), row]));
    const total = data.reduce((sum, row) => sum + row.observations, 0) || 1;
    let cursor = 0;
    return Array.from(grouped.entries()).map(([chromosome, genes], chromosomeIndex) => {
      const value = genes.reduce((sum, row) => sum + row.observations, 0);
      const start = cursor;
      const end = cursor + (value / total) * 360;
      cursor = end;
      let geneCursor = start;
      const geneSegments = genes.map((gene) => {
        const geneStart = geneCursor;
        const geneEnd = geneCursor + (gene.observations / total) * 360;
        geneCursor = geneEnd;
        return { ...gene, start: geneStart, end: geneEnd };
      });
      return { chromosome, value, start, end, geneSegments, color: colors[chromosomeIndex % colors.length] };
    });
  }, [data]);
  return <svg className="sunburst" viewBox="0 0 420 420" role="img" aria-label="Chromosome to gene hierarchy">
    {segments.map((segment) => <g key={segment.chromosome}>
      <path d={ringPath(segment.start, segment.end, 48, 105)} fill={segment.color} stroke="#fff" strokeWidth="2"><title>Chromosome {segment.chromosome}: {fmt(segment.value)} selected observations</title></path>
      {segment.end - segment.start > 10 && <text x={polar(210, 210, 77, (segment.start + segment.end) / 2).x} y={polar(210, 210, 77, (segment.start + segment.end) / 2).y} className="sunburst-label">{segment.chromosome}</text>}
      {segment.geneSegments.map((gene, index) => <path key={`${segment.chromosome}-${gene.gene}`} d={ringPath(gene.start, gene.end, 110, 186)} fill={segment.color} opacity={.45 + (index % 4) * .12} stroke="#fff" strokeWidth="1"><title>{gene.gene}: {fmt(gene.observations)} observations</title></path>)}
    </g>)}
    <circle cx="210" cy="210" r="45" fill="#fff" />
    <text x="210" y="205" textAnchor="middle" className="sunburst-center">CHR</text><text x="210" y="223" textAnchor="middle" className="sunburst-sub">→ GENE</text>
  </svg>;
}

function Histogram({ data, label, suffix = "" }: { data: { bucket: number; count: number }[]; label: string; suffix?: string }) {
  const max = Math.max(...data.map((item) => item.count), 1);
  if (!data.length) return <div className="diagram-empty">This field was not mapped or contained no numeric values.</div>;
  return <div className="histogram" aria-label={label}>{data.map((item) => <div key={item.bucket} title={`${item.bucket}${suffix}: ${fmt(item.count)} observations`}><i style={{ height: `${Math.max((item.count / max) * 100, 2)}%` }} /><span>{item.bucket}{suffix}</span></div>)}</div>;
}

export function AnalysisPanel({ project }: { project: Project }) {
  const { data, isLoading } = useQuery({ queryKey: ["analytics", project.id], queryFn: () => api.analytics(project.id) });
  if (isLoading || !data) return <div className="panel-loading"><LoaderCircle className="spin" /> Computing diagrams</div>;
  const maxChromosome = Math.max(...data.chromosomes.map((item) => item.variants), 1);
  const maxSample = Math.max(...data.sample_burden.map((item) => item.variants), 1);
  const maxClinical = Math.max(...data.clinical_significance.map((item) => item.count), 1);
  return <div className="content analysis-content">
    <div className="analysis-intro"><div><p className="eyebrow">COHORT STRUCTURE</p><h2>Analysis diagrams</h2><p>Every chart below is calculated from the processed project database.</p></div><span><Check /> Observed data</span></div>
    <div className="analysis-grid">
      <section className="diagram-card sunburst-card"><div className="diagram-title"><span><Layers3 /></span><div><h3>Chromosome → gene hierarchy</h3><p>Inner ring: chromosomes · outer ring: leading genes</p></div></div><Sunburst data={data.chromosome_genes} /></section>
      <section className="diagram-card"><div className="diagram-title"><span><Dna /></span><div><h3>Unique variants by chromosome</h3><p>Chromosomal distribution of distinct variant keys</p></div></div><div className="rank-bars chromosome-bars">{data.chromosomes.map((item) => <div key={item.chromosome}><strong>Chr {item.chromosome}</strong><span><i style={{ width: `${(item.variants / maxChromosome) * 100}%` }} /></span><em>{fmt(item.variants)}</em></div>)}</div></section>
      <section className="diagram-card"><div className="diagram-title"><span><Activity /></span><div><h3>Read-depth distribution</h3><p>10-read bins, restricted to 0–300</p></div></div><Histogram data={data.depth_histogram} label="Read depth histogram" /></section>
      <section className="diagram-card"><div className="diagram-title"><span><CircleDot /></span><div><h3>Allele-balance distribution</h3><p>Normalized to a 0–1 scale</p></div></div><Histogram data={data.balance_histogram} label="Allele balance histogram" /></section>
      <section className="diagram-card"><div className="diagram-title"><span><Activity /></span><div><h3>ClinVar significance</h3><p>Automatic annotations available for this project</p></div></div>{data.clinical_significance.length ? <div className="rank-bars">{data.clinical_significance.map((item) => <div key={item.label}><strong title={item.label}>{item.label}</strong><span><i style={{ width: `${(item.count / maxClinical) * 100}%` }} /></span><em>{fmt(item.count)}</em></div>)}</div> : <div className="diagram-empty">ClinVar enrichment is not configured, still running, or found no classifications.</div>}</section>
      <section className="diagram-card sample-burden"><div className="diagram-title"><span><Users /></span><div><h3>Variant burden by sample</h3><p>Top 30 files by distinct variant count</p></div></div><div className="rank-bars">{data.sample_burden.map((item) => <div key={item.sample}><strong title={item.sample}>{item.sample}</strong><span><i style={{ width: `${(item.variants / maxSample) * 100}%` }} /></span><em>{fmt(item.variants)}</em></div>)}</div></section>
    </div>
  </div>;
}

type NetworkKind = "gene_variant" | "gene_gene_cohort" | "patient_patient" | "chromosome_gene" | "disease_disease" | "gene_gene_phenotype" | "tripartite";
const networkOptions: { id: NetworkKind; label: string; group: string; icon: typeof Network }[] = [
  { id: "gene_variant", label: "Gene ↔ variant", group: "Cohort-derived", icon: Dna },
  { id: "gene_gene_cohort", label: "Gene ↔ gene (patients)", group: "Cohort-derived", icon: GitFork },
  { id: "patient_patient", label: "Patient ↔ patient", group: "Cohort-derived", icon: Users },
  { id: "chromosome_gene", label: "Chromosome ↔ gene", group: "Cohort-derived", icon: Layers3 },
  { id: "disease_disease", label: "Disease ↔ disease", group: "Annotation-derived", icon: Network },
  { id: "gene_gene_phenotype", label: "Gene ↔ gene (phenotype)", group: "Annotation-derived", icon: GitFork },
  { id: "tripartite", label: "Gene–disease–series", group: "Annotation-derived", icon: Database },
];

function networkSourceLabel(source?: NetworkData["source"]) {
  if (source === "external_annotation") return "IMPORTED ANNOTATIONS";
  return source === "omim" ? "OMIM RELATIONSHIPS" : "OBSERVED RELATIONSHIPS";
}

function networkSourceDetail(source: NetworkData["source"]) {
  if (source === "external_annotation") return "Imported relationship annotations";
  return source === "cohort" ? "Calculated from this project" : "Automatically enriched and cached from OMIM";
}

function graphPositions(data: NetworkData) {
  const positions = new Map<string, { x: number; y: number }>();
  if (data.layout === "radial") {
    data.nodes.forEach((node, index) => {
      const angle = (index / Math.max(data.nodes.length, 1)) * Math.PI * 2 - Math.PI / 2;
      const radius = data.nodes.length < 7 ? 145 : 186;
      positions.set(node.id, { x: 450 + Math.cos(angle) * radius, y: 240 + Math.sin(angle) * radius });
    });
    return positions;
  }
  const kindOrder = ["chromosome", "gene", "disease", "series", "variant", "patient"];
  const kinds = kindOrder.filter((kind) => data.nodes.some((node) => node.kind === kind));
  data.nodes.forEach((node) => {
    const group = data.nodes.filter((item) => item.kind === node.kind);
    const index = group.findIndex((item) => item.id === node.id);
    const column = kinds.indexOf(node.kind);
    positions.set(node.id, {
      x: kinds.length === 1 ? 450 : 125 + column * (650 / Math.max(kinds.length - 1, 1)),
      y: group.length === 1 ? 240 : 38 + index * (404 / Math.max(group.length - 1, 1)),
    });
  });
  return positions;
}

export function NetworkPanel({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<NetworkKind>("gene_variant");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const { data: enrichment } = useQuery({ queryKey: ["enrichment", project.id], queryFn: () => api.enrichment(project.id), refetchInterval: (query) => ["running", "queued"].includes(query.state.data?.status || "") ? 1500 : false });
  const retry = useMutation({ mutationFn: () => api.retryEnrichment(project.id), onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["enrichment", project.id] }); queryClient.invalidateQueries({ queryKey: ["network", project.id] }); } });
  const { data, isLoading } = useQuery({ queryKey: ["network", project.id, kind, enrichment?.updated_at], queryFn: () => api.network(project.id, kind) });
  const positions = useMemo(() => data ? graphPositions(data) : new Map(), [data]);
  const selectedNode = data?.nodes.find((node) => node.id === selected);
  const maxValue = Math.max(...(data?.nodes.map((node) => node.value) || [1]), 1);
  const highlighted = (node: NetworkData["nodes"][number]) => !search || node.label.toLowerCase().includes(search.toLowerCase());
  return <div className="content network-content">
    <aside className="network-picker"><p className="eyebrow">NETWORK TYPE</p>{["Cohort-derived", "Annotation-derived"].map((group) => <div key={group}><span>{group}</span>{networkOptions.filter((option) => option.group === group).map(({ id, label, icon: Icon }) => <button className={kind === id ? "active" : ""} key={id} onClick={() => { setKind(id); setSelected(null); }}><Icon />{label}</button>)}</div>)}</aside>
    <section className="network-card multi-network">
      <div className="network-title"><div><p className="eyebrow">{networkSourceLabel(data?.source)}</p><h2>{networkOptions.find((option) => option.id === kind)?.label}</h2><p>{data?.description}</p></div><label className="network-search"><Search /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Highlight nodes" /></label></div>
      {isLoading && <div className="panel-loading"><LoaderCircle className="spin" /> Building network</div>}
      {!isLoading && data?.requires_metadata && <div className="metadata-required"><Network />
        <h3>{enrichment?.status === "running" || enrichment?.status === "queued" ? "Automatic enrichment in progress" : "OMIM enrichment is not available yet"}</h3>
        <p>{enrichment?.status === "running" || enrichment?.status === "queued" ? `${enrichment.stage} · ${enrichment.progress}%` : enrichment?.configuration.omim_configured ? "The automatic OMIM stage did not produce relationships yet. Retry it to continue from the shared cache." : "Set OMIM_API_KEY once in the VarVEn environment. New projects will then retrieve and cache gene–disease associations automatically."}</p>
        {enrichment && <div className="enrichment-stats"><span><strong>{fmt(enrichment.omim.genes_processed)}</strong> / {fmt(enrichment.omim.genes_targeted)} genes</span><span><strong>{fmt(enrichment.omim.associations)}</strong> associations</span><span><strong>{fmt(enrichment.omim.genes_cached)}</strong> cached</span></div>}
        {enrichment?.status !== "running" && enrichment?.status !== "queued" && <button className="primary" disabled={!enrichment?.configuration.omim_configured || retry.isPending} onClick={() => retry.mutate()}>{retry.isPending ? <LoaderCircle className="spin" /> : <Activity />} Retry automatic enrichment</button>}
        {!enrichment?.configuration.omim_configured && <code className="config-code">OMIM_API_KEY=your_registered_key</code>}
        {retry.error && <small className="enrichment-error">{retry.error.message}</small>}
      </div>}
      {!isLoading && data && !data.requires_metadata && <>
        <div className="network-frame"><svg viewBox="0 0 900 480" role="img" aria-label={`${kind} network`}>{data.edges.map((edge) => { const source = positions.get(edge.source); const target = positions.get(edge.target); return source && target ? <line key={`${edge.source}-${edge.target}`} x1={source.x} y1={source.y} x2={target.x} y2={target.y} strokeWidth={Math.min(1 + Math.log2(edge.weight + 1), 6)} className={selected && edge.source !== selected && edge.target !== selected ? "faded-edge" : ""}><title>{edge.detail}</title></line> : null; })}{data.nodes.map((node) => { const point = positions.get(node.id); if (!point) return null; const active = highlighted(node); const radius = 9 + Math.sqrt(node.value / maxValue) * 17; const radialAnchor = point.x < 450 ? "end" : "start"; return <g key={node.id} onClick={() => setSelected(node.id)} className={`network-node kind-${node.kind} ${active ? "" : "faded-node"} ${selected === node.id ? "selected" : ""}`} transform={`translate(${point.x} ${point.y})`}><circle r={radius} /><text x={data.layout === "radial" ? (point.x < 450 ? -radius - 6 : radius + 6) : radius + 6} y="4" textAnchor={data.layout === "radial" ? radialAnchor : "start"}>{node.label.length > 28 ? `${node.label.slice(0, 27)}…` : node.label}</text><title>{node.label}: {node.detail}</title></g>; })}</svg></div>
        <div className="network-footer"><div><CircleDot /><span><strong>{data.nodes.length} nodes · {data.edges.length} edges</strong><small>{networkSourceDetail(data.source)}</small></span></div>{selectedNode && <div className="selected-node"><strong>{selectedNode.label}</strong><span>{selectedNode.detail}</span><button onClick={() => setSelected(null)}>×</button></div>}</div>
      </>}
    </section>
  </div>;
}

function CoordinateMap({ data }: { data: GeographyData }) {
  const longitudes = data.cities.map((city) => city.longitude);
  const latitudes = data.cities.map((city) => city.latitude);
  const minLon = Math.min(...longitudes), maxLon = Math.max(...longitudes);
  const minLat = Math.min(...latitudes), maxLat = Math.max(...latitudes);
  const lonSpan = Math.max(maxLon - minLon, 1);
  const latSpan = Math.max(maxLat - minLat, 1);
  const project = (lon: number, lat: number) => ({ x: 55 + ((lon - minLon + lonSpan * .08) / (lonSpan * 1.16)) * 430, y: 35 + ((maxLat - lat + latSpan * .08) / (latSpan * 1.16)) * 430 });
  const max = Math.max(...data.cities.map((city) => city.count), 1);
  return <svg className="coordinate-map" viewBox="0 0 540 500" role="img" aria-label="City-level cohort distribution">
    <rect width="540" height="500" className="map-background" />
    {[1, 2, 3, 4].map((step) => <g key={step}><line x1={step * 108} y1="0" x2={step * 108} y2="500" className="map-grid" /><line x1="0" y1={step * 100} x2="540" y2={step * 100} className="map-grid" /></g>)}
    {data.cities.map((city, index) => { const point = project(city.longitude, city.latitude); const isLeft = index % 2 === 1; const dx = isLeft ? -14 : 14; const dy = index % 3 === 0 ? -12 : 15; return <g key={`${city.city}-${city.region}-${city.country}`} className="city-marker"><line x1={point.x} y1={point.y} x2={point.x + dx * .7} y2={point.y + dy * .7} /><circle cx={point.x} cy={point.y} r={7 + Math.sqrt(city.count / max) * 15} /><text x={point.x + dx} y={point.y + dy} textAnchor={isLeft ? "end" : "start"}>{city.city} · n={city.count}</text><title>{[city.city, city.region, city.country].filter(Boolean).join(", ")}: {city.count} records</title></g>; })}
  </svg>;
}

export function GeographyPanel({ project }: { project: Project }) {
  const queryClient = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["geography", project.id], queryFn: () => api.geography(project.id) });
  const upload = useMutation({ mutationFn: (file: File) => api.uploadGeography(project.id, file), onSuccess: () => queryClient.invalidateQueries({ queryKey: ["geography", project.id] }) });
  if (isLoading || !data) return <div className="panel-loading"><LoaderCircle className="spin" /> Loading geography</div>;
  const max = Math.max(...data.cities.map((city) => city.count), 1);
  return <div className="content geography-content">
    <div className="geo-header"><div><p className="eyebrow">GEOGRAPHY</p><h2>Geographic distribution</h2><p>Upload de-identified city coordinates to enable this view.</p></div>{data.source === "uploaded" && <span className="data-source uploaded">Uploaded metadata</span>}</div>
    <div className="metadata-uploader"><Upload /><div><strong>Geography CSV or TSV</strong><p>Required: <code>patient_id, city, latitude, longitude</code></p></div><label className="secondary">{upload.isPending ? "Uploading" : "Choose file"}<input type="file" accept=".csv,.tsv,.txt" disabled={upload.isPending} onChange={(event) => { const file = event.target.files?.[0]; if (file) upload.mutate(file); }} /></label>{upload.error && <small>{upload.error.message}</small>}</div>
    {data.source === "empty" ? <div className="no-data">No geography metadata has been uploaded.</div> : <div className="geo-grid"><section className="map-card"><CoordinateMap data={data} /></section><section className="geo-summary"><div className="geo-total"><MapPin /><span><small>Mapped records</small><strong>{fmt(data.total)}</strong></span></div><h3>Records by city</h3><div className="rank-bars">{data.cities.map((city) => <div key={`${city.city}-${city.region}-${city.country}`}><strong>{city.city}</strong><span><i style={{ width: `${(city.count / max) * 100}%` }} /></span><em>{city.count}</em></div>)}</div></section></div>}
  </div>;
}
