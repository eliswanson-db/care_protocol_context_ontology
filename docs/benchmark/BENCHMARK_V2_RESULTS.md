# HEDIS benchmark v2: final results, protocol v3 (2026-12-04)

**Final run: 3 runs per cell; majority shown, ties go to the worse outcome. Every cell's three runs were audited.**
- The graph is clinicaldomain v9 (R2RML rev 11; gate 12/12 required, 9/9 optional; adds Protocol Step 3).
- The agent and judge are `databricks-claude-sonnet-5`.
- Method: ADR-0028. Questions, gold, predictions and the hand check (one note per cell, plus overrides):
  `docs/benchmark/questions_v2.yaml`. Raw cells, with every run's context, query, result and per-fact verdicts:
  `docs/benchmark/benchmark_v2.json`.

## How a cell is scored (protocol v3)

Each approach **retrieves in its own way**:
- **Metric views:** their YAML definitions, with each dimension's values.
- **Closure:** the resolved concepts, their edges, and table cards (with column values) for the tables the graph maps.
- **RAG:** the top 20 passages (hybrid BM25 + vector search; each chunk indexed with its document title and section).
- **Genie Ontology:** Genie's own snippets and Pages (recorded 2026-11-25).
- **Graph:** the entity-linked subgraph, the graph schema, and the same table cards closure gets.

Then the same simple agent, told the data runs through 2026-10-30, writes **one read-only SQL query** over the same
lakehouse. Every approach queries the same way, so the approaches differ only in what they retrieve.

Two ways to answer, reported separately:
- **✓ in context (tier 1):** the retrieved context alone states every expected fact.
- **✓ one query (tier 2):** the context plus the one query's result state every fact.

Judging:
- Each expected fact is judged **stated / missing / contradicted**, with verbatim quotes that are checked in code. A
  fact with several parts may be quoted from several places.
- The judge is told the same as-of date as the agent.
- A contradiction is a different value. An empty result states no value, so it can't contradict one.
- Identical evidence always gets the same verdict (judgments are cached on disk).

**Genie One**, a multi-step agent, is judged on its own answer (recorded 2026-11-25).

| Q | Question (short) | Metric views | Closure tables | RAG | Genie Ontology | Ontobricks graph | Genie One |
|---|---|---|---|---|---|---|---|
| 1 | GSD poor control by clinic | ✓ one query | **wrong** (1/3) | no query | ✓ one query | ✓ one query (2/3) | ✓ |
| 2 | 65–75, A1c > 9%, no statin | no query | ✓ one query (2/3) | no query | no query | ✓ one query | ✓ |
| 3 | Diabetes with a kidney complication | no query | ✓ in context | no query | ✓ one query | ✓ one query | ✓ |
| 4 | A1c target, moderate comorbidity | no query | no query | ✓ in context | no query | no query | **wrong** |
| 5 | eGFR: measures, MY2026 codes, where defined | incomplete, 1/3 facts | ✓ one query | incomplete, 2/3 facts | ✓ one query | ✓ one query (2/3) | ✓ |
| 6 | Contraindicated on 2026-10-30 | no query | found none (1/3) | no query | **wrong** | **wrong** (2/3) | ✓ |
| 7 | Why patient 00040be9 is an SPD gap | incomplete, 1/4 facts (1/3) | incomplete, 3/4 facts (2/3) | no query | query failed | incomplete, 2/4 facts (hand) | ✓ |
| 8 | Outside eye exam for patient 0b4f4745 | no query | no query | ✓ in context | no query | no query (1/3) | **wrong** |
| | **Answered** | 1 | 3 | 2 | 3 | 4 | 6 |

"(k/3)" means the shown outcome won k of the three runs. "(hand)" means the hand check overrides the judge.

| Approach | Answered in context | Answered with one query | Total (of 8) |
|---|---|---|---|
| Metric views | 0 | 1 | 1 |
| Closure tables | 1 | 2 | 3 |
| RAG | 2 | 0 | 2 |
| Genie Ontology | 0 | 3 | 3 |
| Ontobricks graph | 0 | 4 | 4 |
| Genie One | 6 (its own answer) | – | 6 |

## What the run shows

- **Each approach answers the questions it is built for.**
  - Metric views: the prebuilt measure (q1).
  - Closure: the hierarchy rollup, straight from its context (q3).
  - RAG: the two document questions, from context alone (q4, q8). The outside eye-exam letter (q8) is in no other
    approach.
  - Genie Ontology: names the right tables for q1, q3 and q5.
- **The graph now answers 4 of 8 (was 1).** It holds the same data as closure, and now queries it the same way
  (SQL over the lakehouse), so the two agree on q2, q3 and q5. The graph also gets q1, where closure's runs split.
- **Neither closure nor the graph answers its "why" question (q7) yet,** for reasons the runs show:
  - The graph's subgraph for patient 00040be9 reaches four other patients' simvastatin orders through the shared
    medication node, and the judge reads those as contradicting "no statin dispensed". The patient's own record
    (one open-ended 2009 order) matches the answer key; hand check: incomplete, not wrong.
  - Closure's queries return eligibility and age, but not the rule.
- **q6 is hard for a single query** (each patient's last eGFR before a date, plus active orders and conditions). Each
  approach that tried counted one or two of the three rules. Genie One, with several queries, answers it.
- **Genie One misses only what it can't reach:** the protocol text (q4) and the Lakebase letter (q8).

## What changed on 2026-12-02 to 12-04

- **The graph queries like everyone else (ADR-0028).** It was the only approach writing SQL against its own triple
  table, which needs self-joins. Now its context ends with the tables its R2RML mapping reads, and it writes SQL over
  the lakehouse. Ontobricks SPARQL was tested and rejected: it silently drops FILTER, property paths and LIMIT, and
  rejects COUNT. GraphQL can't filter or count.
- **RAG fixed:**
  - each chunk is indexed and embedded with its document title and section;
  - keyword ranking uses BM25;
  - 20 passages instead of 5;
  - a patient question also searches the shared protocol documents, not only that patient's letters.
- **Example values:** closure table cards list each string column's values; metric-view context lists each
  dimension's values.
- **Judging:** judges see the whole context (was cut at 24,000 characters); a multi-part fact may be quoted from
  several places; the judge knows the as-of date.
- **The as-of date was restored.** It had been dropped from the question file on 2026-11-25 (after that day's runs);
  a test now guards it.
- **Graph v9** adds Protocol Step 3 (F11); `hedis_facts.yaml` now has no open graph gaps.

## Known caveat

The benchmark runs its gold queries and the agents' SQL as the same user, in the workspace whose query history
Genie Ontology mines. Genie's q6 snippets mirror the q6 gold query's logic, so the Genie columns may have seen
answer-key SQL. Unconfirmed: whether Genie mines all query history on these tables or only each user's own.

## To re-check after Genie's snippet refresh

Re-record and re-score the two Genie columns once the deprecated dev assets drop out of Genie's snippet index:

```
.venv/bin/python -I scripts/record_genie_ontology.py --profiles ECT
PYTHONPATH=src:src/app DATABRICKS_CONFIG_PROFILE=ECT .venv/bin/python -m benchmark.retrieval_eval.run_retrieval_eval \
    --arms genie_ontology,genie_one --final --merge --out benchmark_v2.json
.venv/bin/python -I scripts/benchmark_audit.py
cp docs/benchmark/{benchmark_v2.json,genie_ontology_retrieval_v2.json,questions_v2.yaml} src/app/server/benchmark_data/
```
