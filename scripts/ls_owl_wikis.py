"""Write UC table wikis from the Clinical Study Core OWL (job `ls_owl`, or locally). Beta wikis API.

    .venv/bin/python -I scripts/ls_owl_wikis.py --profile ECT --catalog eli_test_classic_catalog --dry_run
    .venv/bin/python -I scripts/ls_owl_wikis.py --profile ECT --catalog eli_test_classic_catalog [--publish]

One wiki per table named by csl:implementedBy. Several classes can share a table (FAS, PPS and Major protocol
deviation all live in gold_participant_population), so a wiki lists every concept the table holds: definition, the
filter that selects its rows, the key column and its other names, then how the table connects (csl:joinOn).

API: GET / PATCH /api/2.0/knowledge/tables/<catalog.schema.table>/page (update_mask required; PATCH creates).
Ownership, as in scripts/sync_pages.py: a wiki is managed only if its body ends with this script's footer. A wiki
someone else wrote is reported and never changed. Unchanged content (same hash) is not rewritten. Wikis are left
as DRAFT unless --publish: a published wiki is context for everyone's Genie One.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import defaultdict
from pathlib import Path

from rdflib.namespace import OWL, RDF, RDFS, SKOS

FOOTER = "*Managed by scripts/ls_owl_wikis.py · source `clinical_study_core.owl` · content `{h}`*"
FOOTER_RE = re.compile(r"Managed by scripts/ls_owl_wikis\.py · source `clinical_study_core\.owl` · content `(\w+)`")


def wikis(core, sr) -> dict[str, tuple[str, str]]:
    """schema.table -> (description, markdown body without footer)."""
    label = lambda x: str(core.value(x, RDFS.label))
    table_of = {c: str(core.value(c, sr.CSL.implementedBy)) for c in core.subjects(RDF.type, OWL.Class)
                if core.value(c, sr.CSL.implementedBy)}
    by_table = defaultdict(list)
    for c, t in table_of.items():
        by_table[t].append(c)
    out = {}
    for t, classes in sorted(by_table.items()):
        classes.sort(key=label)
        names = ", ".join(label(c) for c in classes)
        lines = [f"Concepts from the Clinical Study Core ontology held in this table: {names}.", ""]
        for c in classes:
            lines += [f"## {label(c)}", "", str(core.value(c, SKOS.definition)), ""]
            where, key = core.value(c, sr.CSL.selectWhere), core.value(c, sr.CSL.keyColumn)
            lines.append(f"- **Rows:** `WHERE {where}`" if where else "- **Rows:** every row")
            if key:
                alt = [str(a) for a in core.objects(c, SKOS.altLabel) if str(a).casefold() != str(key).casefold()]
                lines.append(f"- **Column:** `{key}`" + (f" (also called {', '.join(sorted(alt))})" if alt else ""))
            parents = [label(p) for p in core.objects(c, RDFS.subClassOf)]
            if parents:
                lines.append(f"- **Is a:** {', '.join(sorted(parents))}")
            ex = core.value(c, SKOS.example)
            if ex:
                lines.append(f"- **Example:** {ex}")
            lines.append("")
        joins = []
        for p in sorted(core.subjects(RDF.type, OWL.ObjectProperty), key=label):
            on, d, r = core.value(p, sr.CSL.joinOn), core.value(p, RDFS.domain), core.value(p, RDFS.range)
            if on and (table_of.get(d) == t or table_of.get(r) == t):
                joins.append(f"- {label(d)} **{label(p)}** {label(r)}: `{on}`")
        if joins:
            lines += ["## How it connects", "", *joins, ""]
        out[t] = (f"Holds: {names} (Clinical Study Core ontology). SYNTHETIC demo data.", "\n".join(lines).strip())
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--src_dir", help="Repo src/ (default: next to this script; jobs pass it, as __file__ is unset)")
    ap.add_argument("--profile")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--dry_run", action="store_true")
    a = ap.parse_args()
    a.src_dir = a.src_dir or str(Path(__file__).resolve().parents[1] / "src")
    sys.path.insert(0, a.src_dir)
    from databricks.sdk import WorkspaceClient

    from clinical_study import semantic_rdf as sr

    core = sr.load_graphs(Path(a.src_dir) / "ontology/life_sciences/genie_code_pages")["core"]
    w = WorkspaceClient(profile=a.profile) if a.profile else WorkspaceClient()
    state = "PUBLISHED" if a.publish else "DRAFT"
    blocked = 0
    for t, (desc, body) in wikis(core, sr).items():
        h = hashlib.sha256((desc + body + state).encode()).hexdigest()[:12]
        full = f"{body}\n\n---\n{FOOTER.format(h=h)}"
        name = f"tables/{a.catalog}.{t}/page"
        try:
            cur = w.api_client.do("GET", f"/api/2.0/knowledge/{name}")
        except Exception as e:
            if "No page found" not in str(e):
                raise
            cur = None
        m = FOOTER_RE.search((cur or {}).get("body") or "")
        if cur and not m:
            blocked += 1
            print(f"  SKIP {t}: has a wiki this script did not write (left unchanged)")
            continue
        if m and m.group(1) == h:
            print(f"  ok   {t}: unchanged")
            continue
        print(f"  {'would write' if a.dry_run else 'write'} {t} ({'update' if cur else 'create'}, {state}, "
              f"{len(full)} chars)")
        if a.dry_run:
            print("\n".join("      " + x for x in full.splitlines()[:12]))
            continue
        w.api_client.do("PATCH", f"/api/2.0/knowledge/{name}", query={"update_mask": "body,description,state"},
                        body={"body": full, "description": desc, "state": state})
    if blocked:
        print(f"{blocked} table(s) already have a wiki written by someone else: a human decision, not automated.")


if __name__ == "__main__":
    main()
