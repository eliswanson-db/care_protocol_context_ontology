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
    failed = [r for r in results if r["status"] == "FAIL" and not r["check"].startswith("candidate")]
    review = [r for r in results if r["status"] == "FAIL" and r["check"].startswith("candidate")]
    if review:
        print(f"candidate findings for review (do not fail the job): {len(review)}")
    print(f"run {run_id}: {len(results)} results, {len(failed)} failed")
    if failed:
        raise SystemExit(f"{len(failed)} check(s) failed; see ontology_validation run_id = '{run_id}'")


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
