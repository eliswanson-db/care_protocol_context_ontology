"""OWL -> SKOS -> triples/closure -> Pages round trip, offline (no workspace). Plain script that also runs under pytest.

    .venv/bin/python -I tests/test_owl_semantic.py        # needs the `rdf` extra (rdflib, pyshacl)

The SHACL tests are mutation tests: conforming sources prove nothing unless each shape is shown to fire.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from rdflib import Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from clinical_study import semantic_rdf as sr
from clinical_study.closure import closure_rows

SRC = ROOT / "src/ontology/life_sciences/genie_code_pages"
G = sr.load_graphs(SRC)
SHAPES = sr.load_shapes(SRC)
CORE = G["core"]
M = "http://purl.obolibrary.org/obo/MONDO_"


def test_generated_skos_is_current():
    import ls_build_vocab

    for name, text in ls_build_vocab.build().items():
        assert (SRC / name).read_text(encoding="utf-8") == text, f"{name} stale: rerun scripts/ls_build_vocab.py"


def test_owl_shape():
    classes = [c for c in CORE.subjects(RDF.type, OWL.Class)]
    props = list(CORE.subjects(RDF.type, OWL.ObjectProperty))
    assert len(classes) == 18 and len(props) == 18
    assert len(list(CORE.subject_objects(RDFS.subClassOf))) == 6


def test_sources_conform():
    ok, res = sr.shacl(sr.union(*G.values()), SHAPES)
    assert ok, res[:5]


def test_shapes_fire():
    g = sr.union(*G.values())
    cls = URIRef(sr.CSL + "Site")
    g.remove((cls, RDFS.label, None))                                            # class without a label
    g.add((URIRef(sr.CSL + "Study"), RDFS.label, Literal("Study participant", lang="en")))  # 2nd label + duplicate
    g.remove((URIRef(sr.CSL + "screenedAt"), RDFS.range, None))                  # relation without a range
    a, b = URIRef(M + "0005044"), URIRef(M + "0005149")                          # hypertensive disorder, pulm. HTN
    g.add((a, SKOS.broader, b))                                                  # cycle (b is already under a)
    g.add((a, SKOS.related, b))                                                  # S27
    g.add((a, SKOS.exactMatch, URIRef(M + "0005148")))                           # mapping inside one scheme
    wrc1, wrc2 = sr.class_iri("WRC-V1"), sr.class_iri("WRC-V2")
    g.add((wrc1, sr.CSL.excludesRoot, URIRef(M + "0004982")))                    # pancreatitis: under no WRC root
    g.remove((wrc2, sr.CSL.hasRoot, URIRef(M + "0005098")))                      # revision silently drops stroke
    ok, res = sr.shacl(g, SHAPES)
    msgs = " | ".join(r["message"] for r in res)
    assert not ok
    for expect in ["exactly one label", "share the label", "exactly one named range", "is broader than itself",
                   "SKOS S27", "same scheme", "can never remove anything", "drops root", "exclusion wins"]:
        assert expect in msgs, (expect, msgs[:2000])


def test_closure_from_triples_matches_mondo_closure_input():
    """The skos:broaderTransitive closure over the triples equals the closure of mondo_hier (same KB edges)."""
    inputs = sr.closure_inputs(sr.triple_rows(G))
    via_rdf = {(sr.notation(r["ancestor_code"]), sr.notation(r["descendant_code"]), r["depth"])
               for r in closure_rows(inputs["skos:broaderTransitive"])}
    concepts, edges = sr.read_kb(ROOT / "src/standards/life_sciences")
    hier = [{"code": e["subject"], "parent_code": e["object"], "name": "", "relationship": "is_a"}
            for e in edges if e["predicate"] == "rdfs:subClassOf" and concepts[e["subject"]]["scheme"] == "MONDO"]
    kids = {h["code"] for h in hier}
    hier += [{"code": c, "parent_code": None, "name": "", "relationship": "is_a"}
             for c in concepts if concepts[c]["scheme"] == "MONDO" and c not in kids]
    via_kb = {(r["ancestor_code"], r["descendant_code"], r["depth"]) for r in closure_rows(hier)}
    assert via_rdf == via_kb and len(via_rdf) > 818
    core = {(sr.notation(r["ancestor_code"]), sr.notation(r["descendant_code"]))
            for r in closure_rows(inputs["rdfs:subClassOf"]) if r["depth"] > 0}
    assert ("AnalysisPopulation", "FullAnalysisSet") in core and len(core) == 6


def test_owl_synonyms_reach_the_genie_spaces():
    """Every OWL synonym for a table in a life-sciences space is in that space's column config, and a class picked
    out by a filter on another column (Inclusion criterion) does not rename the key column."""
    import json

    from genie.knowledge_stores import owl_column_synonyms

    syn = owl_column_synonyms()
    assert "Inclusion criterion" not in syn[f"{sr_cat()}.clinical_study_standards.eligibility_criterion"]["criterion_id"]
    assert syn[f"{sr_cat()}.clinical_study.gold_participant_population"]["FASFL"][:2] == ["Full analysis set (FAS)", "FAS"]
    hits = 0
    for f in ["ls_study_analytics", "ls_protocol_evidence", "ls_standards_semantics"]:
        body = json.loads((ROOT / f"resources/{f}.geniespace.json").read_text())
        for t in body["data_sources"].get("tables", []):
            cfg = {c["column_name"]: c for c in t.get("column_configs", [])}
            for col, want in syn.get(t["identifier"], {}).items():
                have = {x.casefold() for x in cfg.get(col, {}).get("synonyms", [])}
                assert {w.casefold() for w in want} <= have, (f, t["identifier"], col)
                hits += 1
    assert hits >= 6, hits


def sr_cat() -> str:
    from genie.knowledge_stores import C

    return C


# ------------------------------------------------------------------------------------------ Pages round trip
def render_pages(core) -> list[dict]:
    """The publisher's payloads with fake Page ids, as the Pages API would return them."""
    classes = sorted(core.subjects(RDF.type, OWL.Class))
    links = {c: f"pages/00000000-0000-0000-0000-{i:012d}" for i, c in enumerate(classes)}
    return [{"name": links[c], **p} for c, p in sr.render_pages(core, "cat", links).items()]


def test_render_is_deterministic_and_marked():
    a, b = sr.render_pages(CORE, "cat"), sr.render_pages(CORE, "cat")
    assert a == b and len(a) == 18
    for c, p in a.items():
        assert p["body"].endswith(f"{sr.MARKER} · {c} · content {p['hash']}")
    assert not any("](/discover/pages/" in p["body"] for p in a.values())  # first pass: no ids, plain titles
    assert sum(p["body"].count("](/discover/pages/") for p in render_pages(CORE)) >= 48  # 2nd pass: both ends


def test_pages_round_trip_is_lossless_and_conforms():
    expected = sr.owl_page_graph(CORE)
    actual, warn = sr.parse_pages(render_pages(CORE) + [{"id": "x", "display_name": "Unrelated", "body": "hi"}], CORE)
    assert not warn, warn
    d = sr.diff_pages(expected, actual)
    assert d == {"missing": [], "extra": []}, d
    ok, res = sr.shacl(sr.union(CORE, actual), SHAPES)
    assert ok, res[:5]
    typed = [(s, p, o) for s, p, o in actual if isinstance(p, URIRef) and str(p).startswith(str(sr.CSL))
             and p not in (sr.CSL.sourceIri, sr.CSL.pageId)]
    assert len(typed) == 18 and len(list(actual.subject_objects(SKOS.broader))) == 6


def test_page_edits_are_caught():
    pages = render_pages(CORE)
    amend = next(p for p in pages if p["display_name"] == "Protocol amendment")
    amend["body"] = amend["body"].replace("**amends** → [Protocol version]", "**amends** → [Study]")  # wrong target
    dev = next(p for p in pages if p["display_name"] == "Major protocol deviation")
    dev["body"] = "\n".join(x for x in dev["body"].splitlines() if "removes from" not in x)  # dropped link
    actual, _ = sr.parse_pages(pages, CORE)
    d = sr.diff_pages(sr.owl_page_graph(CORE), actual)
    assert any("removesFrom" in x for x in d["missing"]) and any("amends Study" in x for x in d["extra"]), d
    ok, res = sr.shacl(sr.union(CORE, actual), SHAPES)
    assert not ok and any("points to a Page whose class is not" in r["message"] for r in res), res


# ------------------------------------------------------------------------------------- full OWL round trip
def _surfaces(pages):
    import json

    import ls_owl_wikis as lw

    p = sr.pages_to_owl(pages)
    lab = sr.label_index(p)
    w = sr.wikis_to_owl({t: b for t, (_, b) in lw.wikis(CORE, sr).items()}, lab)
    spaces = [json.loads((ROOT / f"resources/{f}.geniespace.json").read_text())
              for f in ["ls_study_analytics", "ls_protocol_evidence", "ls_standards_semantics"]]
    return {"pages": p, "wikis": w, "genie": sr.genie_to_owl(spaces, lab)}


def test_full_roundtrip_loses_only_model_metadata():
    """Every fact about a concept comes back; only the ontology header and the model's own annotation-vocabulary
    declarations are lost. Joins come back only from the wikis; Genie adds synonyms the model never had."""
    r = sr.roundtrip_report(CORE, _surfaces(render_pages(CORE)))
    assert set(r["lost"]) == {"header", "vocab"}, {k: v["triples"][:3] for k, v in r["lost"].items()}
    assert r["recovered"] == r["total"] - len(r["lost"]["header"]["triples"]) - len(r["lost"]["vocab"]["triples"])
    assert r["only_from"]["wikis"] == 8  # the 8 join conditions
    assert not r["extra"]["pages"] and not r["extra"]["wikis"]
    assert any("FAS flag" in x for x in r["extra"]["genie"])


def test_roundtrip_reports_a_hand_edit():
    """Delete one relation line from a Page: its label, domain, range and comment are reported lost."""
    pages = render_pages(CORE)
    pg = next(p for p in pages if p["display_name"] == "Major protocol deviation")
    pg["body"] = "\n".join(x for x in pg["body"].splitlines() if not x.startswith("- **removes from**"))
    r = sr.roundtrip_report(CORE, _surfaces(pages))
    lost = r["lost"]["other"]["triples"]
    assert sum("removesFrom" in x for x in lost) >= 3 and not any("joinOn" in x for x in lost), lost


def test_traversal_from_page_links_is_ambiguous():
    t = sr.traversal_report(CORE, render_pages(CORE))
    assert t["edges"] == 24
    assert t["deterministic_from_links"] < t["edges"] / 2 and t["mean_candidates"] > 2, t


# ------------------------------------------------------------------------------------- agent candidate SKOS
def _candidate(mutate=None):
    from rdflib import Graph
    from rdflib.namespace import DCTERMS, PROV

    v, g, c = G["vocab"], sr.class_iri("WRC-V2"), sr.CANDIDATE["WRC-V2"]
    x = Graph()
    x.add((c, RDF.type, sr.CSL.ConceptClass))
    x.add((c, PROV.wasRevisionOf, sr.class_iri("WRC-V1")))
    x.add((c, DCTERMS.source, Literal("CSL-A-PROT-AMD1 §5.1")))
    for p in (sr.CSL.hasRoot, sr.CSL.excludesRoot, sr.CSL.addsRoot):
        for o in v.objects(g, p):
            x.add((c, p, o))
    if mutate:
        mutate(x, c)
    return x


def _fails(x):
    return {r["focus"]: r["detail"] for r in sr.score_candidate(x, G["vocab"]) if r["status"] == "FAIL"}


def test_candidate_scoring():
    assert _fails(_candidate()) == {}
    osa, sas = URIRef(M + "0007147"), URIRef(M + "0005296")  # obstructive vs any sleep apnea syndrome

    def broad_root(x, c):
        for p in (sr.CSL.hasRoot, sr.CSL.addsRoot):
            x.remove((c, p, osa))
            x.add((c, p, sas))
    f = _fails(_candidate(broad_root))
    assert "6 wrongly included" in f["membership"] and "central sleep apnea" in f["membership"], f

    def fake_id(x, c):
        x.add((c, sr.CSL.hasRoot, URIRef(M + "9999999")))
    assert "not a term of the vocabulary" in _fails(_candidate(fake_id))["ids"]

    def mislabel(x, c):
        x.add((osa, SKOS.prefLabel, Literal("sleep apnea", lang="en")))
    assert "the KB calls it" in _fails(_candidate(mislabel))["ids"]

    def dropped_carve_out(x, c):
        x.remove((c, sr.CSL.excludesRoot, URIRef(M + "0005149")))
    f = _fails(_candidate(dropped_carve_out))
    assert "missing MONDO:0005149" in f["carve-outs"] and "wrongly included" in f["membership"], f


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
