# Demo deck spec: from ontologies and documents to governed context

A spec for a 14-slide deck with three live demo segments, about 35 minutes. It covers the OWL/SKOS semantic layer
(`OWL_SEMANTIC_LAYER.md`) and the Genie Code extraction (`GENIE_CODE_DOC_TO_SKOS_JOB.md`).

## Audience and goal

- **Audience:** data, ontology and semantic-layer leads in life sciences, and the architects who support them.
  Customer-neutral: no customer names on any slide.
- **Goal:** they leave believing two things.
  1. A formal model (OWL, SKOS) can drive everything Genie uses (Pages, wikis, synonyms, triples) as code, and
     you can prove nothing was lost.
  2. Agents are the right tool for documents, as long as they propose and something checks them.
  3. The model survives a round trip through the platform with a small, measured loss; the real cost of Pages is
     the loss of exact, typed traversal, so keep the triples and closure tables beside them.
- **One sentence:** model once, publish everywhere by code, let agents propose, and check every step.

## Format

- Databricks corporate template, 16:9, sentence-case headlines. The `databricks-corporate-slides` skill builds this
  offline.
- Every data slide carries the footer *Synthetic · SDTM-/ADaM-shaped · Not submission-ready · Not for clinical use*.
- Headlines state the point. Numbers come from the latest `ls_owl` run (see "Numbers to check" below).

## Slides

### 1. Title
- **Headline:** From ontologies and documents to governed context
- **Sub:** One model, many artifacts, every step checked
- **Visual:** clean title slide.

### 2. The problem
- **Headline:** Domain knowledge lives in ontologies and documents, not where people ask questions
- **Content:** three short columns.
  - Ontologies and vocabularies (OWL, SKOS, MONDO, MeSH) sit in files and tools few analysts open.
  - Protocols and amendments hold the rules that change the answer.
  - Genie and BI need that knowledge as Pages, synonyms, comments and joins. Copying it by hand drifts.
- **Speaker notes:** the cost isn't the first copy, it's every change after it.

### 3. The idea
- **Headline:** Model once, publish everywhere, check everything
- **Visual:** hub diagram. Center: OWL + SKOS files in git. Spokes: Pages, triples table, closure table, table
  wikis, Genie synonyms. A ring labeled "SHACL + round-trip checks" around the spokes.
- **Content:** one line per spoke on what it gives Genie.
- **Speaker notes:** none of the spokes is hand-edited. Change the model, rerun one job.

### 4. What Pages keep, and what they lose
- **Headline:** Pages keep the concepts; the relation types live in the text
- **Visual:** left, an OWL edge "Protocol amendment **amends** Protocol version". Right, the Page: a plain link,
  with "**amends** → Protocol version" written beside it.
- **Content:**
  - A Page holds a title, synonyms, a body and links. Links have no type.
  - So the relation name is written in the body, where people and Genie can read it, and read back from there.
  - The class and relation identifiers come back through conventions we write (a marker line, the relation name).
- **Speaker notes:** say the loss out loud. It builds trust for the round trip on slide 11.

### 5. Demo 1: the import lane (live, about 5 minutes)
- **Headline:** One job turns the model into Pages, tables and Genie context
- **Slide content:** a screenshot of the Semantic Pipeline tab as a fallback, with the click path below.
- **Click path:** see "Demo 1 script".

### 6. Proof, not trust
- **Headline:** Every artifact is checked against its source on every run
- **Content:** four tiles with numbers.
  - 18 of 18 Pages match the model on titles, synonyms, definitions, hierarchy and typed relations.
  - The SKOS closure equals the existing MONDO closure: 10,732 rows.
  - Value-set membership through RDF equals the rule registry: 112 / 114 / 61.
  - 25 of 25 mappings resolve to real rows: 17 class-to-table mappings and 8 joins.
- **Speaker notes:** two independent routes to the same answer. If they disagree, nothing publishes. The Pages check
  covers what Pages are meant to hold; the full-file test is the round trip on slide 11.

### 7. Code or an agent?
- **Headline:** Use code for structure and agents for reading
- **Visual:** two-column table.

  | | Structured source (OWL, SKOS) | Unstructured source (protocols, SOPs) |
  |---|---|---|
  | Best tool | Code | An agent |
  | Why | Exact, repeatable, reviewable diffs | Only an agent can read it |
  | Risk to manage | Garbage in, garbage out | Wrong mappings, prompt injection, leakage |
- **Speaker notes:** an agent on structured input adds cost and variation and no accuracy.

### 8. Demo 2: an agent reads a protocol amendment (live or recorded, about 5 minutes)
- **Headline:** Genie Code proposes the amended value set; the validator scores it
- **Slide content:** the amendment's wording beside the agent's table (wording, MONDO id, label, role). Fallback
  screenshot of the score.
- **Click path:** see "Demo 2 script".

### 9. What the check catches
- **Headline:** A plausible mapping can quietly change who qualifies
- **Content:** the trap. Mapping "obstructive sleep apnea" to the broader "sleep apnea syndrome" looks reasonable,
  and the score shows the effect: 120 conditions against 114 approved, 6 wrongly included, all central sleep apnea,
  which the amendment explicitly excludes.
- **Visual:** a small hierarchy. Sleep apnea syndrome above two children: obstructive (in) and central (out).
- **Speaker notes:** this is a prepared example from the test suite, not a live failure. The recorded agent run got
  it right; say so.

### 10. The pattern to take home
- **Headline:** Documents, reviewed SKOS, code publishes
- **Visual:** a four-box flow. Document → agent proposes SKOS → score + SHACL + human review → code publishes Pages
  and tables.
- **Content:** guardrails, one line each.
  - Agents write candidates to a volume, never Pages.
  - Job tasks auto-approve and run as their identity: scope it to read the source and write one folder.
  - Check lineage for what the agent read. The answer key must stay out of reach.
- **Speaker notes:** SKOS is the contract between the messy part and the repeatable part.

### 11. The round trip: import, then export
- **Headline:** 90% of the model comes back from the platform alone
- **Content:** the OWL is rebuilt from what a user sees (Pages, table wikis, Genie column settings), then diffed
  triple by triple against the source file.

  | Comes back from | Triples (of 267) |
  |---|---|
  | All three together | 239 (90%) |
  | Pages | 231 |
  | Table wikis | 103, including the 8 joins, which only wikis hold |
  | Genie column settings | 39, nothing unique |

  - **Lost (28):** the ontology header (title, version, creator) and the declarations of the model's own annotation
    vocabulary. Nothing about any concept is lost.
  - **Added (15):** Genie synonyms the model never had, like "FAS flag". Read back, the platform can't tell
    model-derived content from hand-written content.
- **Speaker notes:** a little loss is fine. What matters is knowing exactly what it is, and this is measured on every
  run, not estimated.

### 12. Pros and cons of Pages as the home for a model
- **Headline:** Pages win on reach; graphs win on exact traversal
- **Visual:** two columns.

  | Pages (Genie Ontology) | Triples, closure, graph |
  |---|---|
  | Read by Genie One and people, in plain language | Read by code and graph queries |
  | Governed, versioned, linked to tables | Exact, typed, transitive |
  | Links have no type: 4 of 24 typed hops can be followed from links alone, with 3.2 candidates per hop on average | 24 of 24 hops followed exactly; subsumption over 818 MONDO terms in one lookup |
  | Hand edits are easy, so drift is possible (the round trip catches it) | Changes go through the model |
- **Speaker notes:** the biggest cost is deterministic traversal. "Which populations does a major protocol deviation
  remove a participant from?" is one typed hop in the graph; from Pages, it's a link among several that an LLM has
  to read the text to choose. Use both: Pages for reach, the triples and closure tables for exact answers.

### 13. What's next
- **Headline:** The same round trip for metric views, and agents for unmodeled tables
- **Content:**
  - Metric views to RDF Data Cube, dimensions linked to the model's classes, with the same loss report.
  - An agent task for tables with no model yet, scored the way the amendment extraction is.
  - Close the remaining gaps if they matter: an overview Page for the ontology header.
- **Speaker notes:** not built yet. Present it as the plan.

### 14. Takeaways
- **Headline:** Model once, publish by code, let agents propose, check every step
- **Content:** three bullets matching the goal, and the repo link.

### Appendix
- **A1. Architecture:** files in git → `ls_owl` job (owl_to_pages, triples, wikis, validate) → tables in
  `clinical_study_standards` → Pages, wikis, Genie spaces → app tab.
- **A2. Tables:** `ontology_triple`, `ontology_closure`, `ontology_validation`, `ontology_pipeline_link`.
- **A3. Limits today:**
  - The Genie Code task can only be added in the Jobs UI (no Jobs API, bundle or SDK support as of December 2026).
  - Table wikis are in Beta.
  - The Pages API has no related-assets field, so related tables are written in the body.
- **A4. Standards used:** OWL 2, SKOS, SHACL, PROV-O, Dublin Core; MONDO, MED-RT, MeSH, NCIt, ICD-10-CM.

## Demo 1 script (import lane)

Start at the app, life-sciences demo, **Semantic Pipeline** tab.

1. Point at the header: 43 checks, 0 failed, and the run time. "This is the last run of one job."
2. Click **OWL + SKOS source**, open the OWL model link. Show one class with its label, synonyms and definition.
3. Click **ls_owl job**, open **This run**. Show the task graph: owl_to_pages, triples, wikis, validate.
4. Click **Pages**, open **Protocol amendment**. Show "Is a" and the typed "amends" line. Click through to
   Protocol version.
5. Back in the tab, click **Triples + closure**. Show the counts by graph and the closure rows.
6. Click **Validate**. Show the annotation checks passing against real row counts.

## Demo 2 script (agent lane)

1. Click **Protocol amendment**, open the documents volume, show section 5.1 of `CSL-A-PROT-AMD1.md`. Point at
   "Central sleep apnea is not added."
2. Click **Genie Code task**, open the latest run. Show the prompt and the final response table.
3. Click **Candidate SKOS**, open the file in the volume.
4. Click **Score + SHACL**. Show roots, carve-outs, added root and membership: 114 of 114.
5. Leakage: show that table lineage for the run lists only `kb_concept` (query below).

```sql
SELECT event_time, source_table_full_name
FROM system.access.table_lineage
WHERE event_date = current_date() AND entity_type = 'NOTEBOOK'
  AND source_table_full_name LIKE 'eli_test_classic_catalog.clinical_study_standards.%'
ORDER BY event_time DESC
```

## Demo 3 script (export lane, about 3 minutes)

1. In the tab, click **Read the platform**. Point out it reads only Pages, wikis and Genie settings, never the file.
2. Click **Diff vs source**: 239 of 267 back (90%). Show the per-surface rows: Pages 231, wikis 103, Genie 39.
3. Click **Loss report**. Read the two losses (header, vocabulary declarations) and the 15 extra Genie synonyms.
4. Click **Traversal**: 4 of 24 hops from Page links alone, 3.2 candidates per hop. Then open the
   [Major protocol deviation] Page and ask the room which link is "removes from" without reading the text.
5. Optional: open `owl/owl_roundtrip.ttl` in the volume to show the rebuilt OWL.

## Before you present

- Rerun `ls_owl` (`databricks bundle run ls_owl -t ect --profile ECT`) and confirm 0 failed.
- Open the app tab once so it's warm, and open the five links you'll click in background tabs.
- Decide whether Demo 2 is live or recorded. A live Genie Code run takes about 3 minutes and may answer
  differently; keep the recorded run as the fallback.
- If you add a Genie One moment, test the question first. It has not been tested yet.
- Take fallback screenshots of the tab, a Page, the score and the lineage query.

## Numbers to check before each presentation

From the run of 2026-12-17 (run id `d0e21c904685`). Re-read them from the tab before presenting.

| Number | Slide | Source |
|---|---|---|
| 18 Pages, all matching | 5, 6 | tab: Pages, Validate |
| 10,732 closure rows | 6 | tab: Triples + closure |
| 112 / 114 / 61 members | 6 | `ls_owl` triples task log |
| 25 mappings resolve (17 classes, 8 joins) | 6 | tab: Validate |
| 43 checks, 0 failed | 5 | tab header |
| 114 of 114, 6 wrongly included | 8, 9 | tab: Score; test `test_candidate_scoring` |
| 239 of 267 (90%); Pages 231, wikis 103, Genie 39 | 11 | tab: Diff vs source |
| 28 lost (8 header, 20 vocabulary), 15 extra | 11 | tab: Loss report |
| 4 of 24 hops, 3.2 candidates per hop | 12 | tab: Traversal |
