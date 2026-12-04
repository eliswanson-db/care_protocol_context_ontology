# Life-sciences benchmark: final results, protocol v3 (2026-12-04)

The HEDIS counterpart is `BENCHMARK_V2_RESULTS.md`, and the method (ADR-0028) is the same: one harness, one simple
agent, the same five approaches, and Genie One as the reasoning engine. Scoring is described there.

**Final run: 3 runs per cell; majority shown, ties go to the worse outcome. Every cell's three runs were audited.**
- The graph is clinicalstudylab v6. Like every approach, it writes its one query as SQL over the lakehouse; its
  context is the subgraph plus the tables its mapping reads.
- RAG searches the Lakebase `clinical_study` corpus: 8 study documents and 848 monitoring visit reports (top 20
  passages, hybrid BM25 + vector, each chunk indexed with its document title and section).
- Every agent and the judge are told the data runs through 2026-10-31.
- Questions, gold and the hand check: `docs/benchmark/ls_questions.yaml`. Holdout gold:
  `src/benchmark/ls_gold_queries.sql` (5/5). Raw cells: `docs/benchmark/ls_benchmark.json`.
- Run it with `CARE_DEMO=life_sciences_clinical PYTHONPATH=src:src/app DATABRICKS_CONFIG_PROFILE=ECT .venv/bin/python
  -m benchmark.retrieval_eval.run_retrieval_eval --final`.

| Q | Question (short) | Metric views | Closure tables | RAG | Genie Ontology | Ontobricks graph | Genie One |
|---|---|---|---|---|---|---|---|
| 1 | Week 24 % change by arm (R2) | ✓ one query | ✓ one query | no query | ✓ one query (2/3) | ✓ one query | ✓ |
| 2 | Same, baseline BMI ≥ 35 | no query | query failed | no query | no query | found none (1/3) | ✓ |
| 3 | Randomized with a weight-related comorbidity | no query | ✓ one query | no query | no query | ✓ one query | ✓ |
| 4 | What Amendment 1 changed | no query | ✓ in context | ✓ in context | ✓ in context | ✓ in context | ✓ |
| 5 | Where body weight is stored, unit, rule version | no query | ✓ one query (2/3, hand) | incomplete, 1/3 facts | ✓ in context | incomplete, 1/3 facts | ✓ |
| 6 | Prohibited drug started on treatment | no query | ✓ one query | no query | no query | ✓ one query (2/3) | ✓ |
| 7 | Why CSL-A-103-0137 left the PPS | no query (2/3) | ✓ one query | incomplete, 1/2 facts | no query | incomplete, 1/2 facts | ✓ |
| 8 | Qualified only because of sleep apnea | no query | **wrong** (2/3) | no query | no query | **wrong** (1/3) | ✓ |
| 9 | Why SITE-118's Week 24 visits were late | no query | no query | no query | no query | no query | found none |
| | **Answered** | 1 | 6 | 1 | 3 | 4 | 8 |

"(k/3)" means the shown outcome won k of the three runs. "(hand)" means the hand check overrides the judge.

| Approach | Answered in context | Answered with one query | Total (of 9) |
|---|---|---|---|
| Metric views | 0 | 1 | 1 |
| Closure tables | 1 | 5 | 6 |
| RAG | 1 | 0 | 1 |
| Genie Ontology | 2 | 1 | 3 |
| Ontobricks graph | 1 | 3 | 4 |
| Genie One | 8 (its own answer) | – | 8 |

## What the run shows

- **Each approach answers the questions it is built for.**
  - Metric views: the prebuilt endpoint measure (lq1).
  - Closure: the class-membership count (lq3) and the "why" path through the participant's coded history (lq7).
  - RAG: what Amendment 1 changed (lq4), from its passages alone. It answered none before the RAG fixes.
  - Genie Ontology: the amendment and the data layout (lq4, lq5), from its Pages.
  - Graph: the endpoint means (lq1), the class count (lq3) and the dated prohibited-medication count (lq6).
- **Closure now answers 6 of 9 (was 3).** With column values on its table cards it filters `rule_version = 'R2'`
  instead of guessing `'EP-A-WT24.R2'` (lq1, 3 of 3 runs). lq5 and lq6 also pass now (lq6 3 of 3, lq5 2 of 3 with
  the hand check); their queries don't use that filter.
- **Closure and graph hold the same data and query it the same way,** so they agree on lq1, lq3, lq4 and lq6. They
  differ on:
  - **lq7 (why the participant left the PPS):** closure retrieves the participant's coded history rolled up to the
    exclusion root; the graph's subgraph doesn't reach that path, so its query finds the violation but not the
    diagnosis.
  - **lq5:** closure's cards name VSSTRESN and its unit; the graph's queries leave out the variable.
- **lq8 (qualified only because of sleep apnea) is where one query trips:** most runs required OSA but didn't exclude
  participants who also had a protocol-1.0 comorbidity (71 instead of 60).
- **RAG still misses the multi-document questions.** For lq9 the root-cause report is one of 16 near-identical
  SITE-118 reports and ranks well below the top 20; later reports only point back to it.
- **Genie One answers 8 of 9.** It misses lq9 because the monitoring reports are only in Lakebase.

## What changed on 2026-12-02 to 12-04

The same changes as HEDIS (see `BENCHMARK_V2_RESULTS.md`):
- the graph writes SQL over the lakehouse;
- the RAG fixes;
- column and dimension values in context;
- whole-context and multi-part judging, with the as-of date given to the judge;
- the as-of date restored to the question file;
- the question-fitted lexicon entry "monitoring" → SITE-118 removed from LS retrieval.

Hand-check overrides: closure lq5 counts as answered (2 of 3 runs). Its result also lists the 545 weight rows with
no unit, which have no value either, so they don't contradict "kg". The two graph overrides from 2026-11-25 (lq1,
lq5) are dropped: the new runs don't need them.

## Known caveat

As in HEDIS: the gold and agent SQL run as the same user whose query history Genie Ontology mines, so the Genie
columns may have seen answer-key SQL (unconfirmed).

## To re-check

After any change to the LS Pages, comments or Genie spaces:

```
.venv/bin/python -I scripts/record_genie_ontology.py --profiles ECT --questions docs/benchmark/ls_questions.yaml \
    --out docs/benchmark/genie_ontology_retrieval_ls.json
CARE_DEMO=life_sciences_clinical PYTHONPATH=src:src/app DATABRICKS_CONFIG_PROFILE=ECT .venv/bin/python -m \
    benchmark.retrieval_eval.run_retrieval_eval --arms genie_ontology,genie_one --final --merge
.venv/bin/python -I scripts/benchmark_audit.py --demo life_sciences_clinical
cp docs/benchmark/{ls_benchmark.json,genie_ontology_retrieval_ls.json,ls_questions.yaml} src/app/server/benchmark_data/
```
