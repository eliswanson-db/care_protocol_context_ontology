"""Load the OWL + SKOS graphs into a UC triples table and build their closure (serverless job task, job `ls_owl`).

Writes, in <catalog>.clinical_study_standards:
  ontology_triple    one row per RDF triple: graph (core | vocab | mappings | pages), subject, predicate, object,
                     object_kind (iri | literal | bnode), datatype, lang. `pages` rows are written by ls_owl_validate.py.
  ontology_closure   rdfs:subClassOf* over the OWL classes and skos:broaderTransitive over the SKOS vocabulary
                     (shortest distance, depth 0 = self), with KB-style codes (MONDO:0005044) next to the IRIs.

Then checks, and fails before nothing is published if any check fails:
  1. the SKOS closure equals clinical_study_standards.mondo_closure (same KB edges, reached through RDF);
  2. concept-class membership from the RDF (roots minus carve-outs, over ontology_closure) equals membership from
     class_root + mondo_closure, the logic the eligibility engine and the Genie snippets use.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pyspark.sql import SparkSession

TRIPLE_SCHEMA = ("graph string, subject string, predicate string, object string, object_kind string, "
                 "datatype string, lang string")
CLOSURE_SCHEMA = ("relation string, ancestor_iri string, ancestor_code string, ancestor_name string, "
                  "descendant_iri string, descendant_code string, descendant_name string, depth int, "
                  "relationship_path string")
CSL = "https://clinical-study-lab.example/core#"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--schema", default="clinical_study_standards")
    ap.add_argument("--src_dir", required=True, help="Workspace path of the repo's src/")
    a = ap.parse_args()
    sys.path.insert(0, a.src_dir)
    from clinical_study import semantic_rdf as sr
    from clinical_study.closure import closure_rows, validate

    spark = SparkSession.builder.getOrCreate()
    t = f"{a.catalog}.{a.schema}"
    graphs = sr.load_graphs(Path(a.src_dir) / "ontology/life_sciences/genie_code_pages")
    rows = sr.triple_rows(graphs)

    clo = []
    for relation, hier in sr.closure_inputs(rows).items():
        out = closure_rows(hier)
        errs = validate(hier, out)
        if errs:
            raise SystemExit(f"{relation} closure invalid: {errs}")
        clo += [{"relation": relation, "ancestor_iri": r["ancestor_code"], "ancestor_code": sr.notation(r["ancestor_code"]),
                 "ancestor_name": r["ancestor_name"], "descendant_iri": r["descendant_code"],
                 "descendant_code": sr.notation(r["descendant_code"]), "descendant_name": r["descendant_name"],
                 "depth": r["depth"], "relationship_path": r["relationship_path"]} for r in out]

    # Check 1 before anything is written: the RDF route reproduces mondo_closure exactly.
    mine = {(r["ancestor_code"], r["descendant_code"], r["depth"]) for r in clo if r["relation"] == "skos:broaderTransitive"}
    ref = {(r[0], r[1], r[2]) for r in spark.sql(
        f"SELECT ancestor_code, descendant_code, depth FROM {t}.mondo_closure").collect()}
    if mine != ref:
        raise SystemExit(f"SKOS closure != mondo_closure: {len(mine - ref)} only via RDF, {len(ref - mine)} only in "
                         f"mondo_closure, e.g. {sorted(mine ^ ref)[:5]}")
    print(f"  check: skos:broaderTransitive closure == mondo_closure ({len(mine)} rows)")

    # pages and roundtrip rows belong to ls_owl_validate.py; keep them when the table already exists
    keep = []
    if spark.catalog.tableExists(f"{t}.ontology_triple"):
        keep = [r.asDict() for r in spark.table(f"{t}.ontology_triple").where("graph IN ('pages', 'roundtrip')").collect()]
    spark.createDataFrame(rows + keep, TRIPLE_SCHEMA).write.mode("overwrite").option(
        "overwriteSchema", "true").saveAsTable(f"{t}.ontology_triple")
    spark.sql(f"COMMENT ON TABLE {t}.ontology_triple IS 'RDF triples of the Clinical Study Core OWL, the SKOS "
              f"vocabulary and mappings (src/ontology/life_sciences/genie_code_pages), and the Pages exported back "
              f"(graph = pages). One row per triple; objects are IRIs or literals (object_kind). Facts restate the KB "
              f"and rule registry (ADR-0025). Built by scripts/ls_owl_triples.py.'")
    spark.createDataFrame(clo, CLOSURE_SCHEMA).write.mode("overwrite").option(
        "overwriteSchema", "true").saveAsTable(f"{t}.ontology_closure")
    spark.sql(f"COMMENT ON TABLE {t}.ontology_closure IS 'Transitive closure over ontology_triple: relation = "
              f"rdfs:subClassOf (OWL classes) or skos:broaderTransitive (SKOS MONDO view). Shortest distance, depth "
              f"0 = self. ancestor_code/descendant_code use KB codes (MONDO:0005044) so it joins to the other tables. "
              f"The skos rows equal mondo_closure (checked on every build).'")
    print(f"  {t}.ontology_triple: {len(rows)} rows ({', '.join(f'{g}={len(x)}' for g, x in graphs.items())})")
    print(f"  {t}.ontology_closure: {len(clo)} rows")

    # Check 2: class membership through the RDF equals membership through class_root (both use exclusion-wins).
    rdf_members = f"""
      WITH cls AS (SELECT subject AS class_iri, object AS class_id FROM {t}.ontology_triple
                   WHERE graph = 'vocab' AND predicate = 'http://www.w3.org/2004/02/skos/core#notation'
                     AND subject IN (SELECT subject FROM {t}.ontology_triple
                                     WHERE predicate = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
                                       AND object = '{CSL}ConceptClass')),
           rel AS (SELECT c.class_id, t.predicate, t.object AS root FROM cls c JOIN {t}.ontology_triple t
                   ON t.subject = c.class_iri AND t.predicate IN ('{CSL}hasRoot', '{CSL}excludesRoot'))
      SELECT r.class_id, x.descendant_code FROM rel r JOIN {t}.ontology_closure x
        ON x.relation = 'skos:broaderTransitive' AND x.ancestor_iri = r.root AND r.predicate = '{CSL}hasRoot'
      EXCEPT
      SELECT r.class_id, x.descendant_code FROM rel r JOIN {t}.ontology_closure x
        ON x.relation = 'skos:broaderTransitive' AND x.ancestor_iri = r.root AND r.predicate = '{CSL}excludesRoot'"""
    # class_root stores a revision as its delta (WRC-V2 = one added root) and concept_class.extends names the base;
    # the RDF states the resolved roots. Resolve one level of extends (all the registry uses) to compare.
    kb_roots = f"""(SELECT cc.class_id, cr.concept_id, cr.kind FROM
                     (SELECT class_id, class_id AS src FROM {t}.concept_class
                      UNION ALL SELECT class_id, extends FROM {t}.concept_class WHERE extends IS NOT NULL) cc
                     JOIN {t}.class_root cr ON cr.class_id = cc.src)"""
    kb_members = f"""
      SELECT r.class_id, x.descendant_code FROM {kb_roots} r JOIN {t}.mondo_closure x
        ON x.ancestor_code = r.concept_id AND r.kind = 'root'
      EXCEPT
      SELECT r.class_id, x.descendant_code FROM {kb_roots} r JOIN {t}.mondo_closure x
        ON x.ancestor_code = r.concept_id AND r.kind = 'exclude_root'"""
    only_rdf = spark.sql(f"({rdf_members}) EXCEPT ({kb_members})").collect()
    only_kb = spark.sql(f"({kb_members}) EXCEPT ({rdf_members})").collect()
    if only_rdf or only_kb:
        raise SystemExit(f"class membership differs: only via RDF {only_rdf[:5]}, only via class_root {only_kb[:5]}")
    n = spark.sql(f"SELECT class_id, COUNT(*) n FROM ({rdf_members}) GROUP BY class_id ORDER BY class_id").collect()
    print("  check: class membership via RDF == via class_root: " + ", ".join(f"{r.class_id}={r.n}" for r in n))


if __name__ == "__main__":
    main()
