# OWL and SKOS semantic layer (Clinical Study Lab)

One small OWL file, plus SKOS generated from the KB, feeds Pages, table wikis, Genie column synonyms, a triples
table and a closure. SHACL and two parity checks keep them honest. Everything restates facts the KB and the rule
registry already hold (ADR-0025). Nothing new is asserted.

Files: `src/ontology/life_sciences/genie_code_pages/`. Code: `src/clinical_study/semantic_rdf.py`. Job: `ls_owl`.

## What each source graph is

| Graph | File | What it holds | Made by |
|---|---|---|---|
| core | `clinical_study_core.owl` | OWL TBox: 18 classes, 18 relations, table/column/join annotations | hand-written |
| vocab | `clinical_study_vocab.skos.ttl` | SKOS view of MONDO (818 terms, is_a as `skos:broader`), the MED-RT classes the protocol names with their RxNorm members, and the versioned concept classes (WRC-V1/V2, EXCL-MH-V1, CI-STUDY-DRUG-CLASS, PROHIB-CM-V1) | `scripts/ls_build_vocab.py` |
| mappings | `clinical_study_mappings.skos.ttl` | MONDO to MeSH / NCIt / ICD-10-CM mapping links | `scripts/ls_build_vocab.py` |
| shapes | `clinical_study.shapes.ttl` | SHACL rules for all of the above and for the exported Pages | hand-written |

**OWL says what kinds of things exist. SKOS organizes vocabularies.** The concept classes join the two: each one
is an OWL individual of `csl:ConceptClass`, and its roots and carve-outs are SKOS concepts. Membership is never
listed. It is each root and everything under it (`skos:broaderTransitive`), minus anything under a carve-out.

**Mappings are typed, and the type decides what is safe to follow.** `exactMatch` comes from MONDO's own
equivalence. `broadMatch`, `narrowMatch` and `relatedMatch` come from MONDO's qualified cross-references. The one
demo-curated equivalent is a `closeMatch`, which is not transitive. 378 unqualified cross-references are left out
on purpose: an xref with no qualifier doesn't claim two terms mean the same thing.

## What is built from it

| Artifact | Where | How |
|---|---|---|
| Pages | Clinical Domain, 18 published | `scripts/ls_owl_pages.py` (task `owl_to_pages`): deterministic, two passes (create, then link), only Pages with the OWL marker, only when the content hash changed |
| `ontology_triple` | `clinical_study_standards` | every triple of core, vocab and mappings, plus the exported Pages (`graph = 'pages'`) |
| `ontology_closure` | `clinical_study_standards` | `rdfs:subClassOf` over the OWL classes and `skos:broaderTransitive` over the vocabulary, with KB codes beside the IRIs |
| Table wikis | 11 tables, DRAFT | `scripts/ls_owl_wikis.py`: one wiki per table lists every concept it holds, its row filter, key column, other names and joins |
| Genie column synonyms | 3 life-sciences spaces | `src/genie/knowledge_stores.py` (`owl_column_synonyms`): a class's label and `skos:altLabel`s go on its key column, only when that column is the concept (FASFL is the FAS flag; "Inclusion criterion" is not a name for `criterion_id`) |

Comments and metric views are not generated. The `ls_comments` task already owns comments, and OWL has no
measures. The closure over the OWL classes alone is tiny (6 edges). It's kept because SHACL needs subclass
reasoning (FAS counts as an Analysis population) and the same code runs at MONDO scale.

## Checks (`ls_owl` job; `ontology_validation` table, one row per finding)

1. **SKOS closure equals `mondo_closure`.** The same KB edges reached through RDF give the same 10,732 rows.
   Checked before the tables are written.
2. **Class membership through the RDF equals membership through `class_root`.** That's the logic the
   eligibility engine and the Genie snippets use. `class_root` stores WRC-V2 as a change on WRC-V1; the RDF
   states its roots in full; the check resolves one and compares with the other.
3. **SHACL on the sources.** SKOS integrity (one preferred label per language, no cycles, S27 related vs broader,
   S46 exactMatch vs broad/related, mappings only between schemes), OWL readiness for Pages (one label and
   definition per class, unique titles, one domain and range per relation), and concept-class rules: a carve-out
   must sit under a root, a root may not sit under a carve-out, and a revision may not silently drop a root.
4. **Annotations resolve live.** Every implementing table, key column and row filter selects rows, and every
   join returns rows.
5. **Pages check.** The OWL Pages are exported back to SKOS (`pages_export.ttl` in the volume and
   `graph = 'pages'` in the triples table) and compared with what Pages are meant to hold: titles, synonyms,
   definitions, hierarchy and typed relations. Then SHACL, so a link that breaks a domain or range fails. This is a
   check on the publishing path and on hand edits, not on the whole file; that's the next check.
6. **Full OWL round trip.** The OWL is rebuilt from the platform alone (Pages, table wikis, Genie column settings)
   and diffed triple by triple against the source file. See "The round trip" below.
7. **Traversal.** How many typed hops can be followed from Page links alone, against the triples table.

SHACL and the comparison answer different questions. SHACL says the Pages still obey the model. The comparison
says nothing was lost or added. `tests/test_owl_semantic.py` checks that each SHACL rule actually fires: it breaks
one thing per rule and expects that rule's message.

## Run

```bash
.venv/bin/python -I scripts/ls_build_vocab.py            # after the KB or registry changes (CI: --check)
.venv/bin/python -I scripts/genie_knowledge.py           # after the OWL synonyms change
.venv/bin/python -I tests/test_owl_semantic.py           # offline, about a minute (pip install -e '.[rdf]')
databricks bundle deploy -t ect --profile ECT
databricks bundle run ls_owl -t ect --profile ECT
```

`owl_to_pages` writes the layout `parse_pages` reads, so the round trip is exact. The check earns its keep when
someone edits a Page by hand: the next run reports what changed and whether it still obeys the model.

## Agent extraction (Genie Code), scored

For sources only an agent can read, the pattern is documents → candidate SKOS → scored and reviewed → published by
code. `GENIE_CODE_DOC_TO_SKOS_JOB.md` has Genie Code read Protocol Amendment 1 and write the amended comorbidity
class as SKOS into `candidates/` in the volume. `ls_owl` scores it against the approved class: roots, carve-outs,
MONDO ids and labels, and membership over the hierarchy (a plausible wrong root, "sleep apnea syndrome", adds 6
central sleep apnea conditions). Findings go to `ontology_validation` as `candidate_*` and never fail the job.

## The round trip: import, then export

The question: if the OWL file were lost, how much of it could be rebuilt from what the platform holds? The
`validate` task reads only what a user sees (the Pages, the table wikis and the Genie column settings), rebuilds an
OWL graph (`owl_roundtrip.ttl` in the volume, `graph = 'roundtrip'` in the triples table) and diffs it against
`clinical_study_core.owl` triple by triple. Run of 2026-12-17:

| Comes back from | Triples of 267 | Only from here |
|---|---|---|
| All three | 239 (90%) | |
| Pages | 231 | 136 |
| Table wikis | 103 | 8 (the join conditions) |
| Genie column settings | 39 | 0 |

- **Lost (28).** The ontology header (8: title, version, creator, description) and the declarations of the model's
  own annotation vocabulary (20). Nothing about any concept or relation is lost.
- **Added (15).** Synonyms in the Genie spaces that the model never had ("FAS flag"). Read back, the platform can't
  tell model-derived content from hand-written content.
- **Conventions it depends on.** Class IRIs come from the marker line on each Page and relation IRIs from the relation
  name (`has protocol version` becomes `hasProtocolVersion`). The relation type itself is text in the body. Change
  the convention or edit the text by hand and the round trip reports what it lost (`test_roundtrip_reports_a_hand_edit`).

**The biggest cost is deterministic traversal.** Page links have no type. Of the 24 typed hops in the model, 4 can
be followed from Page links alone; on average a Page offers 3.2 candidate targets for a hop, and up to 5. Asking
"which population does a major protocol deviation remove a participant from" is one typed hop in the triples table
and a choice among several links on the Page, made by reading the text. Subsumption over the vocabulary (818 MONDO
terms, 10,732 closure rows) isn't in Pages at all. Pages give reach (Genie One, people, plain language); the triples
and closure tables give exact answers. Keep both.

## See it: the Semantic Pipeline tab

The app (life-sciences demo, tab **Semantic Pipeline**) draws the layer as three lanes: import by code, extract by an
agent, and export (the round trip, with the loss report and traversal). Each step shows its status from the latest `ls_owl` run, and clicking
it lists links out to the real objects: the source files, the job and run, every Page, the tables, the wikis, the
Genie spaces, the Genie Code job and run, the candidate file and the score.

The links come from `ontology_pipeline_link`, written by the `validate` task. That task runs as the job owner, so the
app needs nothing beyond SELECT on `clinical_study_standards`: no job, Pages or Genie permissions, and no ids in its
config. The tab shows the state as of the last run; rerun `ls_owl` to refresh it.

## Queries worth showing

```sql
-- WRC-V2 members, straight from the RDF: roots minus carve-outs over the closure
WITH r AS (
  SELECT t.predicate, t.object AS root FROM clinical_study_standards.ontology_triple t
  WHERE t.subject = 'https://clinical-study-lab.example/vocab/class/WRC-V2'
    AND t.predicate IN ('https://clinical-study-lab.example/core#hasRoot',
                        'https://clinical-study-lab.example/core#excludesRoot'))
SELECT DISTINCT c.descendant_code, c.descendant_name
FROM r JOIN clinical_study_standards.ontology_closure c ON c.ancestor_iri = r.root
WHERE r.predicate LIKE '%hasRoot'
  AND c.descendant_iri NOT IN (SELECT c2.descendant_iri FROM r r2
       JOIN clinical_study_standards.ontology_closure c2 ON c2.ancestor_iri = r2.root
       WHERE r2.predicate LIKE '%excludesRoot');

-- Which mappings are safe to follow for one MONDO term
SELECT predicate, object FROM clinical_study_standards.ontology_triple
WHERE graph = 'mappings' AND subject = 'http://purl.obolibrary.org/obo/MONDO_0005148';
```

## Caveats

- **Benchmark context.** Published wikis and the new column synonyms are context for Genie One and the Genie
  Agents. They restate existing facts, so ADR-0025 parity holds, but A1/A2 runs before and after deploy are not
  like-for-like. Wikis are written as DRAFT unless `--publish`.
- **Licenses.** Labels and definitions come from the already-vendored KB subsets (MONDO CC-BY 4.0, MeSH, NCIt,
  ICD-10-CM, MED-RT, RxNorm). Each scheme names its source and license. No MedDRA, SNOMED CT or CDISC Library content.
- **Wikis API is Beta.** `PATCH /api/2.0/knowledge/tables/<table>/page` creates or updates. A wiki this script
  didn't write is reported and never changed.
