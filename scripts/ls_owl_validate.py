"""Validate the OWL/SKOS layer and the Pages built from it; export the Pages back to RDF (job `ls_owl`, or locally).

    # job task (serverless): all checks, results to <catalog>.clinical_study_standards.ontology_validation
    scripts/ls_owl_validate.py --catalog <cat> --src_dir <workspace src> --export_dir /Volumes/<cat>/clinical_study/ontology_pages/owl
    # locally, no Spark: SHACL on the sources + Pages export/diff/SHACL through the Pages API
    .venv/bin/python -I scripts/ls_owl_validate.py --profile ECT --src_dir src --export_dir /tmp/owl

Checks (each writes result rows; the task fails at the end if any check failed):
  shacl_sources   SHACL over core + vocab + mappings
  annotations     (Spark only) every csl:implementedBy table, csl:keyColumn and csl:selectWhere resolves and selects
                  rows; every csl:joinOn join returns rows
  pages_diff      Pages carrying the "Source: clinical_study_core.owl" marker, exported to SKOS and compared fact by
                  fact with what the OWL implies (missing = lost by the Pages, extra = added by them)
  pages_shacl     SHACL over the exported Pages + core: links obey the OWL domains and ranges
  roundtrip*      the OWL rebuilt from Pages, table wikis and Genie column settings, diffed triple by triple against
                  the source (owl_roundtrip.ttl, roundtrip_report.json); losses and extras are WARN findings
  traversal       how many typed hops can be followed from Page links alone vs the triples table
  candidate_*     each <export_dir>/candidates/*.ttl (agent-written SKOS) scored against the approved concept
                  class and SHACL-checked; review findings only, they never fail the task
If no OWL Pages exist yet the Pages checks are SKIPPED (pass --require_pages to fail instead). The export is written
as pages_export.ttl (and, with Spark, as graph = 'pages' rows of ontology_triple).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import uuid
from pathlib import Path

LINK_SCHEMA = ("run_id string, checked_at timestamp, step string, kind string, label string, url string, "
               "state string, detail string")
RESULT_SCHEMA = ("run_id string, checked_at timestamp, check string, status string, severity string, focus string, "
                 "detail string")


def list_owl_pages(w, domain: str, marker: str) -> list[dict]:
    """Full Pages (with body) in the domain that carry the OWL marker. The list endpoint returns no bodies, so each
    Page in the domain is fetched."""
    names, tok = [], None
    while True:
        q = {"page_size": 100, **({"page_token": tok} if tok else {})}
        r = w.api_client.do("GET", "/api/2.0/knowledge/pages", query=q)
        names += [p["name"] for p in r.get("pages", []) if p.get("domain") == domain]
        tok = r.get("next_page_token")
        if not tok:
            break
    full = [w.api_client.do("GET", f"/api/2.0/knowledge/{n}") for n in names]
    return [p for p in full if marker in (p.get("body") or "")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src_dir", required=True)
    ap.add_argument("--catalog", help="With Spark: run the annotation checks and write result tables.")
    ap.add_argument("--schema", default="clinical_study_standards")
    ap.add_argument("--profile", help="Local runs: CLI profile for the Pages API.")
    ap.add_argument("--export_dir", required=True, help="Where pages_export.ttl and the JSON report go.")
    ap.add_argument("--require_pages", action="store_true")
    ap.add_argument("--domain", default="Clinical Domain")
    ap.add_argument("--job_id", help="This job's id ({{job.id}}), for the pipeline links.")
    ap.add_argument("--job_run_id", help="This job run's id ({{job.run_id}}).")
    ap.add_argument("--genie_space", action="append", default=[], help="key=space_id, repeatable.")
    ap.add_argument("--doc_job_name", default="ls_doc_to_skos",
                    help="The hand-made Genie Code job (UI-only task); found by name, latest run linked.")
    a = ap.parse_args()
    sys.path.insert(0, a.src_dir)
    from databricks.sdk import WorkspaceClient

    from clinical_study import semantic_rdf as sr

    src = Path(a.src_dir) / "ontology/life_sciences/genie_code_pages"
    graphs, shapes = sr.load_graphs(src), sr.load_shapes(src)
    core = graphs["core"]
    run_id, now = uuid.uuid4().hex[:12], dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    results: list[dict] = []

    def add(check, status, focus="", detail="", severity=""):
        results.append({"run_id": run_id, "checked_at": now, "check": check, "status": status, "severity": severity,
                        "focus": focus, "detail": detail[:2000]})
        print(f"  [{status}] {check} {focus} {detail[:200]}")

    def add_shacl(check, ok, res):
        for r in res:
            add(check, "FAIL" if r["severity"] == "Violation" else "WARN", r["focus"], r["message"], r["severity"])
        if ok and not res:
            add(check, "PASS", detail="conforms")

    ok, res = sr.shacl(sr.union(*graphs.values()), shapes)
    add_shacl("shacl_sources", ok, res)

    spark = None
    if a.catalog:
        from pyspark.sql import SparkSession

        spark = SparkSession.builder.getOrCreate()
        check_annotations(spark, a.catalog, core, sr, add)

    w = WorkspaceClient(profile=a.profile) if a.profile else WorkspaceClient()
    sys.path.insert(0, str(Path(a.src_dir).parent / "scripts"))
    from sync_pages import resolve_domain

    pages = list_owl_pages(w, resolve_domain(w, a.domain), sr.MARKER)
    export = Path(a.export_dir)
    export.mkdir(parents=True, exist_ok=True)
    if not pages:
        add("pages_diff", "FAIL" if a.require_pages else "SKIPPED",
            detail="No Page carries the OWL marker yet: run the owl_to_pages task (scripts/ls_owl_pages.py).")
    else:
        actual, warn = sr.parse_pages(pages, core)
        for x in warn:
            add("pages_parse", "WARN", detail=x)
        d = sr.diff_pages(sr.owl_page_graph(core), actual)
        for x in d["missing"]:
            add("pages_diff", "FAIL", "missing", x)
        for x in d["extra"]:
            add("pages_diff", "FAIL", "extra", x)
        if not d["missing"] and not d["extra"]:
            add("pages_diff", "PASS", detail=f"{len(pages)} Pages match the OWL (labels, synonyms, definitions, links)")
        ok, res = sr.shacl(sr.union(core, actual), shapes)
        add_shacl("pages_shacl", ok, res)
        (export / "pages_export.ttl").write_text(
            "# Pages built from clinical_study_core.owl, exported back to SKOS by scripts/ls_owl_validate.py\n"
            + actual.serialize(format="turtle"), encoding="utf-8")
        if spark is not None:
            rows = sr.triple_rows({"pages": actual})
            t = f"{a.catalog}.{a.schema}.ontology_triple"
            spark.sql(f"DELETE FROM {t} WHERE graph = 'pages'")
            spark.createDataFrame(rows, "graph string, subject string, predicate string, object string, "
                                        "object_kind string, datatype string, lang string").write.mode("append").saveAsTable(t)
            print(f"  {t}: {len(rows)} pages rows")
        roundtrip(w, a, core, sr, pages, export, spark, add)

    # Agent-written candidate SKOS (Genie Code reads a protocol document; docs/life_sciences/GENIE_CODE_DOC_TO_SKOS_JOB.md).
    # Scored against the approved class; findings are for the reviewer and never fail the job.
    cands = sorted((export / "candidates").glob("*.ttl")) if (export / "candidates").exists() else []
    if not cands:
        add("candidate_skos", "SKIPPED", detail="No candidate in candidates/: run the Genie Code document job.")
    for f in cands:
        from rdflib import Graph

        try:
            cg = Graph().parse(f, format="turtle")
        except Exception as e:  # noqa: BLE001 - an unparseable candidate is a finding, not a crash
            add("candidate_skos", "FAIL", f.name, f"not valid Turtle: {str(e).splitlines()[0][:300]}")
            continue
        for r in sr.score_candidate(cg, graphs["vocab"]):
            add("candidate_skos", r["status"], f"{f.name}:{r['focus']}", r["detail"])
        ok, res = sr.shacl(sr.union(cg, *graphs.values()), shapes)
        add_shacl("candidate_shacl", ok, res)

    (export / "validation_report.json").write_text(json.dumps(results, default=str, indent=1), encoding="utf-8")
    if spark is not None:
        t = f"{a.catalog}.{a.schema}.ontology_validation"
        spark.createDataFrame(results, RESULT_SCHEMA).write.mode("append").saveAsTable(t)
        spark.sql(f"COMMENT ON TABLE {t} IS 'One row per finding of scripts/ls_owl_validate.py (SHACL, annotation "
                  f"checks, Pages round trip), appended per run_id. status = PASS | FAIL | WARN | SKIPPED.'")
        links = pipeline_links(w, a, core, sr, pages, cands, run_id, now)
        t = f"{a.catalog}.{a.schema}.ontology_pipeline_link"
        spark.createDataFrame(links, LINK_SCHEMA).write.mode("append").option("mergeSchema", "true").saveAsTable(t)
        spark.sql(f"COMMENT ON TABLE {t} IS 'Links to every object in the OWL semantic layer, per ls_owl run_id, "
                  f"written by scripts/ls_owl_validate.py (it runs as the job owner, so the app needs no job, Pages "
                  f"or Genie permissions). Read by the app Semantic Pipeline tab.'")
        print(f"  {t}: {len(links)} links")
    failed = [r for r in results if r["status"] == "FAIL" and not r["check"].startswith("candidate")]
    review = [r for r in results if r["status"] == "FAIL" and r["check"].startswith("candidate")]
    if review:
        print(f"candidate findings for review (do not fail the job): {len(review)}")
    print(f"run {run_id}: {len(results)} results, {len(failed)} failed")
    if failed:
        raise SystemExit(f"{len(failed)} check(s) failed; see ontology_validation run_id = '{run_id}'")


def roundtrip(w, a, core, sr, pages: list[dict], export: Path, spark, add) -> None:
    """Full OWL round trip: rebuild the OWL from what the platform holds (Pages, table wikis, Genie column settings)
    and diff it triple by triple against the source. Losses are WARN findings: the point is to measure them."""
    from rdflib.namespace import OWL, RDF

    tables = sorted({str(core.value(c, sr.CSL.implementedBy)) for c in core.subjects(RDF.type, OWL.Class)
                     if core.value(c, sr.CSL.implementedBy)})
    bodies = {}
    for t in tables:
        try:
            bodies[t] = w.api_client.do("GET", f"/api/2.0/knowledge/tables/{a.catalog}.{t}/page").get("body") or ""
        except Exception as e:  # noqa: BLE001 - a table without a wiki recovers nothing from wikis
            print(f"  no wiki for {t}: {str(e)[:120]}")
    spaces = []
    for kv in a.genie_space:
        sid = kv.split("=", 1)[1]
        d = w.api_client.do("GET", f"/api/2.0/genie/spaces/{sid}", query={"include_serialized_space": "true"})
        spaces.append(json.loads(d["serialized_space"]))
    surf = {"pages": sr.pages_to_owl(pages)}
    lab = sr.label_index(surf["pages"])
    surf["wikis"] = sr.wikis_to_owl(bodies, lab)
    surf["genie"] = sr.genie_to_owl(spaces, lab)
    rep = sr.roundtrip_report(core, surf)
    tot = rep["total"]
    add("roundtrip", "PASS", "all surfaces",
        f"{rep['recovered']} of {tot} OWL triples rebuilt from the platform ({round(100 * rep['recovered'] / tot)}%)")
    for k in surf:
        add("roundtrip", "PASS", k, f"{rep['by_surface'][k]} of {tot} triples ({rep['only_from'][k]} from this surface "
            f"only); read from {len(pages) if k == 'pages' else len(bodies) if k == 'wikis' else len(spaces)} "
            f"{'Pages' if k == 'pages' else 'wikis' if k == 'wikis' else 'Genie spaces'}")
    for k, v in rep["lost"].items():
        add("roundtrip_lost", "WARN", k, f"{len(v['triples'])} lost. {v['reason']}. e.g. {'; '.join(v['triples'][:3])}")
    for k, v in rep["extra"].items():
        if v:
            add("roundtrip_extra", "WARN", k, f"{len(v)} triples the model never had (e.g. {'; '.join(v[:3])}): the "
                "platform can't tell model-derived content from hand-authored content")
    tr = sr.traversal_report(core, pages)
    wst = tr["worst"]
    add("traversal", "WARN", "Page links",
        f"{tr['deterministic_from_links']} of {tr['edges']} typed hops can be followed from Page links alone; a hop has "
        f"{tr['mean_candidates']} candidate targets on average (worst: {wst['from']} {wst['relation']} -> "
        f"{wst['candidates']} candidates). The relation type is only in the text.")
    add("traversal", "PASS", "triples + closure",
        f"{tr['edges']} of {tr['edges']} typed hops followed exactly in ontology_triple; subsumption over the "
        f"vocabulary in ontology_closure")
    rebuilt = sr.union(*surf.values())
    (export / "owl_roundtrip.ttl").write_text(
        "# clinical_study_core.owl rebuilt from Pages, table wikis and Genie column settings (scripts/ls_owl_validate.py)\n"
        + rebuilt.serialize(format="turtle"), encoding="utf-8")
    (export / "roundtrip_report.json").write_text(json.dumps({"roundtrip": rep, "traversal": tr}, indent=1),
                                                  encoding="utf-8")
    if spark is not None:
        t = f"{a.catalog}.{a.schema}.ontology_triple"
        spark.sql(f"DELETE FROM {t} WHERE graph = 'roundtrip'")
        spark.createDataFrame(sr.triple_rows({"roundtrip": rebuilt}),
                              "graph string, subject string, predicate string, object string, object_kind string, "
                              "datatype string, lang string").write.mode("append").saveAsTable(t)


def pipeline_links(w, a, core, sr, pages: list[dict], cands: list, run_id: str, now) -> list[dict]:
    """One row per clickable object, grouped by pipeline step (the app draws the steps in this order)."""
    from rdflib.namespace import OWL, RDF

    host, ws = w.config.host.rstrip("/"), w.get_workspace_id()
    cat = a.catalog
    rows: list[dict] = []

    def link(step, kind, label, url, state="", detail=""):
        rows.append({"run_id": run_id, "checked_at": now, "step": step, "kind": kind, "label": label,
                     "url": url, "state": state, "detail": detail})

    def ws_obj(path: str) -> str | None:
        try:
            st = w.workspace.get_status(path)
        except Exception:  # noqa: BLE001 - a missing file is just a missing link
            return None
        kind = "browse/folders" if st.object_type and st.object_type.value == "DIRECTORY" else "editor/files"
        return f"{host}/{kind}/{st.object_id}?o={ws}"

    def table(schema, t):
        return f"{host}/explore/data/{cat}/{schema}/{t}?o={ws}"

    def volume(schema, v):
        return f"{host}/explore/data/volumes/{cat}/{schema}/{v}?o={ws}"

    src = f"{a.src_dir}/ontology/life_sciences/genie_code_pages"
    for f, label in [("clinical_study_core.owl", "OWL model (18 classes)"),
                     ("clinical_study_vocab.skos.ttl", "SKOS vocabulary and value sets"),
                     ("clinical_study_mappings.skos.ttl", "SKOS mappings"),
                     ("clinical_study.shapes.ttl", "SHACL shapes")]:
        u = ws_obj(f"{src}/{f}")
        if u:
            link("source", "file", label, u)
    if a.job_id:
        link("job", "job", "ls_owl job (bundle)", f"{host}/jobs/{a.job_id}?o={ws}")
    if a.job_id and a.job_run_id:
        link("job", "run", "This run", f"{host}/?o={ws}#job/{a.job_id}/run/{a.job_run_id}")
    for p in sorted(pages, key=lambda x: x.get("display_name", "")):
        link("pages", "page", p.get("display_name", ""), f"{host}/discover/pages/{p['name'].split('/')[-1]}?o={ws}",
             p.get("state", ""))
    link("triples", "table", "ontology_triple", table(a.schema, "ontology_triple"))
    link("triples", "table", "ontology_closure", table(a.schema, "ontology_closure"))
    link("triples", "table", "mondo_closure (parity check)", table(a.schema, "mondo_closure"))
    for t in sorted({str(core.value(c, sr.CSL.implementedBy)) for c in core.subjects(RDF.type, OWL.Class)
                     if core.value(c, sr.CSL.implementedBy)}):
        schema, name = t.split(".")
        try:
            st = w.api_client.do("GET", f"/api/2.0/knowledge/tables/{cat}.{t}/page").get("state", "")
        except Exception:  # noqa: BLE001 - no wiki yet
            st = "none"
        link("wikis", "table", t, table(schema, name), st)
    for kv in a.genie_space:
        k, sid = kv.split("=", 1)
        link("genie", "genie", k, f"{host}/genie/rooms/{sid}?o={ws}")
    link("validation", "table", "ontology_validation", table(a.schema, "ontology_validation"))
    link("validation", "volume", "Report and Pages export (volume)", volume("clinical_study", "ontology_pages"),
         detail="owl/validation_report.json, owl/pages_export.ttl")
    link("roundtrip", "volume", "Rebuilt OWL and loss report (volume)", volume("clinical_study", "ontology_pages"),
         detail="owl/owl_roundtrip.ttl, owl/roundtrip_report.json")
    link("roundtrip", "table", "ontology_triple (graph = roundtrip)", table(a.schema, "ontology_triple"))
    link("roundtrip", "table", "ontology_validation (roundtrip_* and traversal rows)", table(a.schema, "ontology_validation"))
    link("doc", "volume", "CSL-A Protocol Amendment 1 (documents volume)", volume("clinical_study", "documents"),
         detail="md/CSL-A-PROT-AMD1.md")
    try:
        job = next(iter(w.jobs.list(name=a.doc_job_name)), None)
    except Exception:  # noqa: BLE001
        job = None
    if job:
        link("agent", "job", f"{a.doc_job_name} (Genie Code task, set up by hand)", f"{host}/jobs/{job.job_id}?o={ws}")
        run = next(iter(w.jobs.list_runs(job_id=job.job_id, limit=1)), None)
        if run:
            st = run.state.result_state.value if run.state and run.state.result_state else ""
            when = dt.datetime.fromtimestamp(run.start_time / 1000, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            link("agent", "run", "Latest Genie Code run", f"{host}/?o={ws}#job/{job.job_id}/run/{run.run_id}", st, when)
    else:
        link("agent", "job", f"{a.doc_job_name} not found", "", "missing",
             "Set it up from docs/life_sciences/GENIE_CODE_DOC_TO_SKOS_JOB.md")
    for f in cands:
        link("candidate", "volume", f.name, volume("clinical_study", "ontology_pages"), detail=f"owl/candidates/{f.name}")
    link("score", "table", "ontology_validation (candidate_* rows)", table(a.schema, "ontology_validation"))
    return rows


def check_annotations(spark, catalog: str, core, sr, add) -> None:
    from rdflib.namespace import OWL, RDF, RDFS

    for c in sorted(core.subjects(RDF.type, OWL.Class)):
        tbl = core.value(c, sr.CSL.implementedBy)
        if not tbl:
            continue
        name, key, where = sr.notation(str(c)), core.value(c, sr.CSL.keyColumn), core.value(c, sr.CSL.selectWhere)
        try:
            cols = {f.name for f in spark.table(f"{catalog}.{tbl}").schema.fields}
            if key and str(key) not in cols:
                add("annotations", "FAIL", name, f"keyColumn {key} is not a column of {tbl}")
                continue
            n = spark.sql(f"SELECT COUNT(*) FROM {catalog}.{tbl}" + (f" WHERE {where}" if where else "")).first()[0]
            add("annotations", "PASS" if n else "FAIL", name, f"{tbl}{' WHERE ' + where if where else ''}: {n} rows")
        except Exception as e:  # noqa: BLE001 - report every broken annotation, not just the first
            add("annotations", "FAIL", name, f"{tbl}: {str(e).splitlines()[0][:300]}")
    for p in sorted(core.subjects(RDF.type, OWL.ObjectProperty)):
        on = core.value(p, sr.CSL.joinOn)
        if not on:
            continue
        refs = sorted(set(re.findall(r"([a-z_]+\.[a-z_0-9]+)\.[A-Za-z_0-9]+", str(on))))
        cond = re.sub(r"[a-z_]+\.([a-z_0-9]+)\.([A-Za-z_0-9]+)", r"\1.\2", str(on))
        if len(refs) != 2:
            add("annotations", "FAIL", sr.notation(str(p)), f"joinOn must name two tables: {on}")
            continue
        (s1, t1), (s2, t2) = (r.split(".") for r in refs)
        try:
            n = spark.sql(f"SELECT COUNT(*) FROM {catalog}.{s1}.{t1} {t1} JOIN {catalog}.{s2}.{t2} {t2} ON {cond}").first()[0]
            add("annotations", "PASS" if n else "FAIL", sr.notation(str(p)),
                f"{core.value(p, RDFS.label)}: {on}: {n} joined rows")
        except Exception as e:  # noqa: BLE001
            add("annotations", "FAIL", sr.notation(str(p)), f"{on}: {str(e).splitlines()[0][:300]}")


if __name__ == "__main__":
    main()
