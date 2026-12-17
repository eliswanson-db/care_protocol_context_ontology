import { ArrowRight, BookOpen, Bot, Database, ExternalLink, FileSearch, FileText, Layers, Play, RefreshCw, ShieldCheck, Sparkles, Table2, Workflow } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { ls, type Pipeline, type PipelineCheck, type PipelineLink } from "../../lsApi";
import { Card, Chip, ErrorBox, Loading, Table, toneFor } from "./ui";

// The OWL/SKOS semantic layer end to end (docs/life_sciences/OWL_SEMANTIC_LAYER.md), as of the latest ls_owl run.
// Every step links out to the real object. Status comes from ontology_validation; links from ontology_pipeline_link.

type Tone = "good" | "bad" | "warn" | "info" | "muted";
type Step = {
  key: string; title: string; icon: typeof Play; what: string; checks?: string[]; linkStep?: string;
  status: (p: Pipeline) => { tone: Tone; text: string };
};

const links = (p: Pipeline, step: string) => p.links.filter((l) => l.step === step);
const checks = (p: Pipeline, prefixes: string[]) => p.checks.filter((c) => prefixes.some((x) => c.check.startsWith(x)));
const n = (v: string | number) => Number(v).toLocaleString();

function fromChecks(p: Pipeline, prefixes: string[]): { tone: Tone; text: string } {
  const cs = checks(p, prefixes);
  if (!cs.length) return { tone: "muted", text: "not run" };
  if (cs.every((c) => c.status === "SKIPPED")) return { tone: "muted", text: "skipped" };
  const fail = cs.filter((c) => c.status === "FAIL").length;
  return fail ? { tone: "bad", text: `${fail} failed` } : { tone: "good", text: `${cs.filter((c) => c.status === "PASS").length} pass` };
}

const IMPORT: Step[] = [
  { key: "source", title: "OWL + SKOS source", icon: FileText,
    what: "The model (18 classes, typed relations), the SKOS vocabulary and value sets generated from the KB, and the SHACL rules. Versioned in git.",
    status: (p) => ({ tone: links(p, "source").length ? "good" : "muted", text: `${links(p, "source").length} files` }) },
  { key: "job", title: "ls_owl job", icon: Play,
    what: "One bundle job, deployed as code. Publishes Pages, loads triples, builds the closure, writes wikis, validates.",
    status: (p) => ({ tone: links(p, "job").some((l) => l.kind === "run") ? "good" : "muted", text: "deployed" }) },
  { key: "pages", title: "Pages", icon: BookOpen, checks: ["pages_"],
    what: "One Page per class, written by code. Links between Pages carry the relation name, since Page links have no type.",
    status: (p) => {
      const pg = links(p, "pages");
      const pub = pg.filter((l) => l.state === "PUBLISHED").length;
      const c = fromChecks(p, ["pages_"]);
      return { tone: c.tone === "bad" ? "bad" : pub === pg.length && pg.length ? "good" : "warn", text: `${pub}/${pg.length} published` };
    } },
  { key: "triples", title: "Triples + closure", icon: Database,
    what: "Every triple as a Delta row, and the transitive closure over subClassOf and skos:broader. The build fails unless the SKOS closure equals mondo_closure and class membership equals class_root.",
    status: (p) => ({ tone: p.triples.length ? "good" : "muted", text: `${n(p.triples.reduce((a, t) => a + Number(t.n), 0))} triples` }) },
  { key: "wikis", title: "Table wikis", icon: Table2,
    what: "One wiki per table the model maps to, listing every concept the table holds, its filter, key column and joins.",
    status: (p) => {
      const w = links(p, "wikis");
      const pub = w.filter((l) => l.state === "PUBLISHED").length;
      return { tone: pub === w.length && w.length ? "good" : "warn", text: pub === w.length ? `${w.length} published` : `${w.length - pub} draft` };
    } },
  { key: "genie", title: "Genie synonyms", icon: Sparkles,
    what: "Class labels and synonyms added to the column settings of the three life-sciences Genie spaces.",
    status: (p) => ({ tone: links(p, "genie").length ? "good" : "muted", text: `${links(p, "genie").length} spaces` }) },
  { key: "validation", title: "Validate", icon: ShieldCheck, checks: ["shacl_sources", "annotations"],
    what: "SHACL over the model and vocabulary, and a check that every table, column, filter and join the model names resolves to real rows.",
    status: (p) => fromChecks(p, ["shacl_sources", "annotations"]) },
];

const AGENT: Step[] = [
  { key: "doc", title: "Protocol amendment", icon: FileSearch,
    what: "An unstructured source: CSL-A Protocol Amendment 1 names conditions in plain words, with traps (central sleep apnea is not added).",
    status: () => ({ tone: "good", text: "1 document" }) },
  { key: "agent", title: "Genie Code task", icon: Bot,
    what: "Genie Code reads the document and maps each condition to a MONDO term, using only kb_concept. Set up by hand: the task type has no API or bundle support yet.",
    status: (p) => {
      const r = links(p, "agent").find((l) => l.kind === "run");
      return r ? { tone: toneFor(r.state === "SUCCESS" ? "PASS" : r.state) as Tone, text: r.state.toLowerCase() || "ran" } : { tone: "muted", text: "not run" };
    } },
  { key: "candidate", title: "Candidate SKOS", icon: Layers,
    what: "The agent writes a candidate concept class to a volume, never a Page. A person reviews it before anything is published.",
    status: (p) => ({ tone: links(p, "candidate").length ? "good" : "muted", text: `${links(p, "candidate").length} file` }) },
  { key: "score", title: "Score + SHACL", icon: ShieldCheck, checks: ["candidate_"],
    what: "Scored against the approved class: roots, carve-outs, MONDO ids, labels, and membership over the hierarchy. Review findings, never a job failure.",
    status: (p) => fromChecks(p, ["candidate_"]) },
];

const rt = (p: Pipeline, focus: string) => p.checks.find((c) => c.check === "roundtrip" && c.focus === focus);
const EXPORT: Step[] = [
  { key: "rt_read", title: "Read the platform", icon: BookOpen, checks: ["roundtrip"], linkStep: "roundtrip",
    what: "Read back only what a user sees: the Pages, the table wikis and the Genie column settings. No access to the OWL file.",
    status: (p) => {
      const s = ["pages", "wikis", "genie"].filter((k) => rt(p, k)).length;
      return s ? { tone: "good", text: `${s} surfaces` } : { tone: "muted", text: "not run" };
    } },
  { key: "rt_rebuild", title: "Rebuilt OWL", icon: Layers, linkStep: "roundtrip",
    what: "An OWL graph rebuilt from those surfaces alone. Class IRIs come from each Page's marker line and relation IRIs from the relation name, so both depend on conventions we write.",
    status: (p) => ({ tone: rt(p, "all surfaces") ? "good" : "muted", text: rt(p, "all surfaces") ? "written" : "not run" }) },
  { key: "rt_diff", title: "Diff vs source", icon: FileSearch, checks: ["roundtrip"], linkStep: "roundtrip",
    what: "Every triple of the source OWL file, checked against the rebuilt graph. Shows which surface gave each fact back.",
    status: (p) => {
      const m = rt(p, "all surfaces")?.detail.match(/(\d+) of (\d+).*\((\d+)%\)/);
      return m ? { tone: "good", text: `${m[1]}/${m[2]} back (${m[3]}%)` } : { tone: "muted", text: "not run" };
    } },
  { key: "rt_loss", title: "Loss report", icon: ShieldCheck, checks: ["roundtrip_lost", "roundtrip_extra"], linkStep: "roundtrip",
    what: "What didn't come back and why, plus what the platform added that the model never had. Losses are findings, not failures.",
    status: (p) => {
      const l = checks(p, ["roundtrip_lost"]).length, e = checks(p, ["roundtrip_extra"]).length;
      return l + e ? { tone: "warn", text: `${l} lost, ${e} extra` } : { tone: checks(p, ["roundtrip"]).length ? "good" : "muted", text: "none" };
    } },
  { key: "rt_traversal", title: "Traversal", icon: Database, checks: ["traversal"], linkStep: "triples",
    what: "The main cost of Pages: links have no type. From a Page you can't tell which link is 'removes from' without reading the text. The triples table follows every hop exactly.",
    status: (p) => {
      const m = checks(p, ["traversal"]).find((c) => c.focus === "Page links")?.detail.match(/^(\d+) of (\d+)/);
      return m ? { tone: "warn", text: `${m[1]}/${m[2]} hops from links` } : { tone: "muted", text: "not run" };
    } },
];

function StepCard({ s, p, on, pick }: { s: Step; p: Pipeline; on: boolean; pick: () => void }) {
  const st = s.status(p);
  const Icon = s.icon;
  return (
    <button onClick={pick}
      className={`flex w-44 shrink-0 flex-col gap-1.5 rounded-lg border p-2.5 text-left transition ${on ? "border-primary bg-primary/5" : "border-border bg-surface hover:border-primary/60"}`}>
      <div className="flex items-center gap-1.5 text-[12.5px] font-semibold"><Icon className="h-4 w-4 text-primary" />{s.title}</div>
      <Chip tone={st.tone}>{st.text}</Chip>
    </button>
  );
}

function Lane({ title, sub, steps, p, sel, setSel }: { title: string; sub: string; steps: Step[]; p: Pipeline; sel: string; setSel: (k: string) => void }) {
  return (
    <Card title={title} sub={sub}>
      <div className="flex flex-wrap items-center gap-1.5">
        {steps.map((s, i) => (
          <div key={s.key} className="flex items-center gap-1.5">
            {i > 0 && <ArrowRight className="h-4 w-4 shrink-0 text-muted" />}
            <StepCard s={s} p={p} on={sel === s.key} pick={() => setSel(s.key)} />
          </div>
        ))}
      </div>
    </Card>
  );
}

function LinkList({ rows }: { rows: PipelineLink[] }) {
  if (!rows.length) return <div className="text-[12px] text-muted">No links recorded for this step in the latest run.</div>;
  return (
    <div className="grid gap-1 sm:grid-cols-2 xl:grid-cols-3">
      {rows.map((l) => (
        <div key={l.label + l.url} className="flex items-center justify-between gap-2 rounded-md border border-border bg-surface-2 px-2 py-1.5">
          <div className="min-w-0">
            {l.url
              ? <a href={l.url} target="_blank" rel="noreferrer" className="flex items-center gap-1 truncate text-[12.5px] font-medium text-primary hover:underline">{l.label}<ExternalLink className="h-3 w-3 shrink-0" /></a>
              : <span className="text-[12.5px] font-medium">{l.label}</span>}
            {l.detail && <div className="truncate font-mono text-[10.5px] text-muted">{l.detail}</div>}
          </div>
          {l.state && <Chip tone={toneFor(l.state === "PUBLISHED" || l.state === "SUCCESS" ? "PASS" : l.state === "DRAFT" ? "candidate" : l.state)}>{l.state.toLowerCase()}</Chip>}
        </div>
      ))}
    </div>
  );
}

function Counts({ rows, k }: { rows: Record<string, string>[]; k: string }) {
  return (
    <div className="flex flex-wrap gap-2">
      {rows.map((r) => (
        <div key={r[k]} className="rounded-md border border-border bg-surface-2 px-2.5 py-1.5">
          <div className="font-mono text-[11px] text-muted">{r[k]}</div>
          <div className="text-lg font-bold tabular-nums">{n(r.n)}</div>
        </div>
      ))}
    </div>
  );
}

function Detail({ s, p }: { s: Step; p: Pipeline }) {
  const cs: PipelineCheck[] = s.checks ? checks(p, s.checks) : [];
  let extra: ReactNode = null;
  if (s.key === "triples")
    extra = (
      <div className="space-y-2">
        <div><div className="mb-1 text-[11px] font-semibold uppercase text-muted">Triples by graph</div><Counts rows={p.triples} k="graph" /></div>
        <div><div className="mb-1 text-[11px] font-semibold uppercase text-muted">Closure rows by relation</div><Counts rows={p.closure} k="relation" /></div>
      </div>
    );
  return (
    <Card title={s.title} sub={s.what}>
      <div className="space-y-3">
        {extra}
        <LinkList rows={links(p, s.linkStep ?? s.key)} />
        {cs.length > 0 && (
          <Table rows={cs} cols={[
            { key: "status", label: "Result", render: (r: PipelineCheck) => <Chip tone={toneFor(r.status)}>{r.status}</Chip> },
            { key: "check", label: "Check", className: "font-mono" },
            { key: "focus", label: "On", className: "font-mono" },
            { key: "detail", label: "Detail" },
          ]} />
        )}
      </div>
    </Card>
  );
}

export function SemanticPipeline() {
  const [p, setP] = useState<Pipeline | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sel, setSel] = useState("pages");
  const load = (refresh = false) => {
    setError(null);
    ls.pipeline(refresh).then(setP).catch((e) => setError(String(e)));
  };
  useEffect(() => load(), []);
  if (error) return <ErrorBox error={error} />;
  if (!p) return <Loading what="Reading the latest ls_owl run" />;
  if (!p.run_id) return <ErrorBox error={`No pipeline run yet: ${p.error ?? ""}`} />;
  const core = p.checks.filter((c) => !c.check.startsWith("candidate"));
  const failed = core.filter((c) => c.status === "FAIL").length;
  const step = [...IMPORT, ...AGENT, ...EXPORT].find((s) => s.key === sel) ?? IMPORT[2];
  return (
    <div className="space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Workflow className="h-5 w-5 text-primary" />
          <h2 className="text-base font-semibold">Semantic pipeline: OWL and documents to Pages, triples and Genie context, and back</h2>
        </div>
        <div className="flex items-center gap-2 text-[12px] text-muted">
          <Chip tone={failed ? "bad" : "good"}>{core.length} checks, {failed} failed</Chip>
          <span>run <span className="font-mono">{p.run_id}</span> · {String(p.checked_at ?? "").slice(0, 16).replace("T", " ")} UTC</span>
          <button onClick={() => { setP(null); load(true); }} title="Re-read the latest run" className="rounded border border-border p-1 hover:border-primary"><RefreshCw className="h-3.5 w-3.5" /></button>
        </div>
      </div>
      {p.links_error && <ErrorBox error={`Links not available yet (rerun ls_owl): ${p.links_error}`} />}
      <Lane title="1 · Import, by code" sub="Exact and repeatable: the model is the source, code publishes every artifact." steps={IMPORT} p={p} sel={sel} setSel={setSel} />
      <Lane title="2 · Extract, by an agent" sub="For sources only an agent can read. The agent proposes SKOS; it is scored and reviewed before code publishes." steps={AGENT} p={p} sel={sel} setSel={setSel} />
      <Lane title="3 · Export, the round trip" sub="Rebuild the OWL from the platform alone and measure what survives. A little loss is expected; the point is to know exactly what." steps={EXPORT} p={p} sel={sel} setSel={setSel} />
      <div className="rounded-lg border border-dashed border-border px-3 py-2 text-[12px] text-muted">
        Next, not built: metric views to RDF Data Cube, with the same round trip and loss report.
      </div>
      <Detail s={step} p={p} />
    </div>
  );
}
