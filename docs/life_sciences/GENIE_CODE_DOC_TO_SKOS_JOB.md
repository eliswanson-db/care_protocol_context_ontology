# Demo: Genie Code turns a protocol document into candidate SKOS, and the validator scores it

The reproducible path publishes Pages from the OWL with code (`ls_owl`, task `owl_to_pages`). This is the other half
of the pattern, for sources only an agent can read: **documents → candidate SKOS (agent) → scored and reviewed →
published by code.** Genie Code reads CSL-A Protocol Amendment 1 and writes the amended weight-related comorbidity
class as SKOS. `ls_owl` scores it against the approved class in the rule registry.

**Why the amendment.** It names conditions in plain words ("prediabetes", "obstructive sleep apnea"), so the agent
has to resolve each one to the right MONDO term. And it has traps: "Central sleep apnea is not added", and the
carve-outs still apply. Picking "sleep apnea syndrome" (MONDO:0005296) as the root looks reasonable and quietly adds
6 central sleep apnea conditions. The score reports membership over the hierarchy, so that shows up as "120
conditions vs 114 approved; 6 wrongly included (central sleep apnea syndrome, ...)".

## Why this job is set up by hand

The Genie Code task can only be added in the Jobs UI. It's not in the bundle schema, the Jobs API or the SDKs
(checked against the Nov 25, 2026 docs, the Jobs API reference, SDK v0.176.0 and CLI main). Everything around it is
code: the document is staged by `ls_load_documents`, scoring is the `validate` task of `ls_owl`. Keep this job out
of anything that must be reproducible.

## Set up (ECT)

1. Job: the empty `ls_owl_to_pages` job (id 682223451834645) can be reused. Rename it `ls_doc_to_skos` and replace
   its parameters with the three below, or create a new job. Run as `eli.swanson@databricks.com`, which needs READ
   on the documents volume and WRITE on `clinical_study/ontology_pages`.

   | Parameter | Value |
   |---|---|
   | `doc_path` | `/Volumes/eli_test_classic_catalog/clinical_study/documents/md/CSL-A-PROT-AMD1.md` |
   | `out_path` | `/Volumes/eli_test_classic_catalog/clinical_study/ontology_pages/owl/candidates/wrc_v2_from_amendment.ttl` |
   | `catalog` | `eli_test_classic_catalog` |

2. Add a task `doc_to_skos`, type **Genie Code**, with the prompt below. Run it.
3. `databricks bundle run ls_owl -t ect --profile ECT`. The `candidate_skos` and `candidate_shacl` rows in
   `clinical_study_standards.ontology_validation` (and `validation_report.json` in the volume) are the score.

## Prompt (task `doc_to_skos`)

```text
Extract one versioned concept class from a protocol amendment as SKOS (Turtle), for human review.

Read the document at {{doc_path}} in full. It amends the weight-related comorbidity class used by inclusion
criterion 3 of study CSL-A.

Write the amended class, as it stands after the amendment, to {{out_path}} (create the folder if needed).

Rules:
- Use only the document for what is in the class. To turn each condition into a MONDO term, look it up in
  {{catalog}}.clinical_study_standards.kb_concept (scheme = 'MONDO') by label and definition. Do not read any
  other table (in particular not concept_class, class_root, eligibility_criterion or rule tables).
- A condition named in the document is a root: the class covers it and every more specific form of it.
  A condition the document says is an exception is a carve-out.
- If no MONDO term fits a condition exactly, do not pick a broader one: leave it out and say so in a comment.

Use exactly this shape and these IRIs:

@prefix skos:    <http://www.w3.org/2004/02/skos/core#> .
@prefix prov:    <http://www.w3.org/ns/prov#> .
@prefix dcterms: <http://purl.org/dc/terms/> .
@prefix csl:     <https://clinical-study-lab.example/core#> .
@prefix cand:    <https://clinical-study-lab.example/candidate/> .
@prefix obo:     <http://purl.obolibrary.org/obo/> .

cand:WRC-V2 a csl:ConceptClass ;
    skos:prefLabel "Weight-related comorbidity (amended)"@en ;
    skos:notation "WRC-V2" ;
    prov:wasRevisionOf <https://clinical-study-lab.example/vocab/class/WRC-V1> ;
    dcterms:source "<document id> §<section>" ;
    csl:hasRoot obo:MONDO_xxxxxxx , ... ;        # every root after the amendment, unchanged ones included
    csl:excludesRoot obo:MONDO_xxxxxxx , ... ;   # carve-outs
    csl:addsRoot obo:MONDO_xxxxxxx , ... .       # roots the amendment adds

# one block per MONDO term used above
obo:MONDO_xxxxxxx skos:prefLabel "<label exactly as in kb_concept>"@en ;
    skos:scopeNote "<the words the document used>"@en .

Final response: the file path, a table of document wording -> MONDO id -> kb_concept label, and every condition
you could not map, with the reason.
```

## What gets checked

- **Against the approved class** (`semantic_rdf.score_candidate`): the revision link, roots, carve-outs and added
  roots, each as extra or missing with labels; every MONDO id the KB doesn't have; every label that doesn't match
  the KB; and **membership** (roots and everything under them, minus carve-outs) against the approved 114.
- **SHACL** over the candidate plus the vocabulary: SKOS integrity, carve-outs must sit under a root, a root may not
  sit under a carve-out, a revision may not silently drop a root.
- The findings are for the reviewer. They never fail the `ls_owl` job.

## Caveats

- **Leakage.** The answer is in `class_root` and the rule registry. The prompt forbids reading them, but a prompt
  isn't a permission. Open the run's conversation and check the tool calls. A run that read `class_root` scores
  perfectly and proves nothing.
- **Not deterministic.** Run it a few times and compare scores.
- **The reviewed version already exists.** In this demo the approved class is the registry's WRC-V2, so there's
  nothing to promote. At a customer, the reviewed candidate is committed and code publishes it.
- **Auto-approval.** Genie Code job tasks act without review, as the run-as identity, and the document is
  untrusted input. Scope the identity to read the document and write only to the candidates folder.
