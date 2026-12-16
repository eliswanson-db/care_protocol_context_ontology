"""Publish the Clinical Study Core OWL as DRAFT Pages (job `ls_owl`, task owl_to_pages; or locally). Deterministic.

    .venv/bin/python -I scripts/ls_owl_pages.py --profile ECT --catalog eli_test_classic_catalog [--dry_run]

One Page per owl:Class (18), in the layout semantic_rdf.parse_pages reads back, so ls_owl_validate.py can check the
round trip. Two passes: create any missing Page (to get its id), then write every body with real links
([Title](/discover/pages/<id>)). Only Pages whose body carries the OWL marker are ever touched, and only when their
content hash changed. Every other Page in the domain is left alone. A Page whose title an unrelated published Page
already holds is reported, not forced. Pages are DRAFT unless --publish; the ls_owl job publishes them.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from rdflib import URIRef


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--src_dir", help="Repo src/ (jobs pass it; __file__ is unset there)")
    ap.add_argument("--domain", default="Clinical Domain")
    ap.add_argument("--profile")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--dry_run", action="store_true")
    a = ap.parse_args()
    a.src_dir = a.src_dir or str(Path(__file__).resolve().parents[1] / "src")
    sys.path.insert(0, a.src_dir)
    sys.path.insert(0, str(Path(a.src_dir).parent / "scripts"))
    from databricks.sdk import WorkspaceClient
    from sync_pages import resolve_domain

    from clinical_study import semantic_rdf as sr

    core = sr.load_graphs(Path(a.src_dir) / "ontology/life_sciences/genie_code_pages")["core"]
    w = WorkspaceClient(profile=a.profile) if a.profile else WorkspaceClient()
    domain = resolve_domain(w, a.domain)
    state = "PUBLISHED" if a.publish else "DRAFT"
    marker = re.compile(re.escape(sr.MARKER) + r" · (\S+) · content (\w+)")

    names, tok = [], None
    while True:
        r = w.api_client.do("GET", "/api/2.0/knowledge/pages", query={"page_size": 100, **({"page_token": tok} if tok else {})})
        names += [p["name"] for p in r.get("pages", []) if p.get("domain") == domain]
        tok = r.get("next_page_token")
        if not tok:
            break
    owned: dict[URIRef, tuple[str, str, str]] = {}  # class IRI -> (page name, hash, state)
    for n in names:
        p = w.api_client.do("GET", f"/api/2.0/knowledge/{n}")
        m = marker.search(p.get("body") or "")
        if m:
            owned[URIRef(m.group(1))] = (n, m.group(2), p.get("state"))
    print(f"  domain {a.domain}: {len(names)} Pages, {len(owned)} from the OWL")

    def payload(p: dict) -> dict:
        return {k: p[k] for k in ("display_name", "description", "synonyms", "body")} | {"state": state}

    # pass 1: create the missing Pages (plain-text links for now) so every class has a Page id
    blocked = []
    for c, p in sr.render_pages(core, a.catalog).items():
        if c in owned:
            continue
        print(f"  create {p['display_name']}")
        if a.dry_run:
            continue
        try:
            r = w.api_client.do("POST", "/api/2.0/knowledge/pages", body={"domain": domain, **payload(p)})
            owned[c] = (r["name"], p["hash"], state)
        except Exception as e:
            if "already exists" not in str(e):
                raise
            blocked.append(p["display_name"])
            print(f"    BLOCKED: title already held by another Page in {a.domain}; left for a human to resolve")
    if a.dry_run:
        return

    # pass 2: real links everywhere; rewrite only what changed
    links = {c: v[0] for c, v in owned.items()}
    n_upd = 0
    for c, p in sr.render_pages(core, a.catalog, links).items():
        if c not in owned:
            continue
        name, h, st = owned[c]
        if h == p["hash"] and st == state:
            continue
        try:
            w.api_client.do("PATCH", f"/api/2.0/knowledge/{name}",
                            query={"update_mask": "display_name,description,synonyms,body,state"}, body=payload(p))
            n_upd += 1
        except Exception as e:
            if "already exists" not in str(e):
                raise
            blocked.append(p["display_name"])
            print(f"    BLOCKED: {p['display_name']} can't be {state}: another published Page holds the title")
    print(f"  {len(owned)} OWL Pages ({state}); {n_upd} written with links; {len(blocked)} blocked: {blocked}")
    if blocked:
        raise SystemExit(f"{len(blocked)} Page(s) blocked by an existing title: {blocked}")


if __name__ == "__main__":
    main()
