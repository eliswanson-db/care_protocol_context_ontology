"""Semantic Pipeline tab (demo life_sciences_clinical): the OWL/SKOS layer end to end, as of the latest ls_owl run.

Read-only. Everything comes from tables in clinical_study_standards written by the ls_owl job
(docs/life_sciences/OWL_SEMANTIC_LAYER.md): ontology_validation (check results), ontology_pipeline_link (a link to
every object, written by the job owner, so the app needs no job, Pages or Genie permissions), ontology_triple and
ontology_closure (live counts). Nothing here calls a workspace API.
"""

from __future__ import annotations

import time

from fastapi import APIRouter

from ..config import CATALOG
from ..warehouse import run_sql

router = APIRouter(prefix="/ls")
DEMO = "life_sciences_clinical"
STD = f"{CATALOG}.clinical_study_standards"
_cache: dict = {}


def _safe(sql: str, params: dict | None = None) -> tuple[list[dict], str | None]:
    try:
        return run_sql(sql, params), None
    except RuntimeError as e:  # a table not built yet: show the step as not run, don't fail the tab
        return [], str(e)[:300]


def _build() -> dict:
    latest, err = _safe(f"SELECT run_id, max(checked_at) AS checked_at FROM {STD}.ontology_validation "
                        f"GROUP BY run_id ORDER BY checked_at DESC LIMIT 1")
    if not latest:
        return {"demo_id": DEMO, "run_id": None, "error": err or "ls_owl has not run yet"}
    rid = latest[0]["run_id"]
    checks, _ = _safe(f"SELECT check, status, focus, detail FROM {STD}.ontology_validation WHERE run_id = :rid "
                      f"ORDER BY check, status, focus", {"rid": rid})
    links, lerr = _safe(f"SELECT step, kind, label, url, state, detail FROM {STD}.ontology_pipeline_link "
                        f"WHERE run_id = :rid ORDER BY step, kind, label", {"rid": rid})
    triples, _ = _safe(f"SELECT graph, COUNT(*) AS n FROM {STD}.ontology_triple GROUP BY graph ORDER BY graph")
    closure, _ = _safe(f"SELECT relation, COUNT(*) AS n FROM {STD}.ontology_closure GROUP BY relation ORDER BY relation")
    return {"demo_id": DEMO, "run_id": rid, "checked_at": latest[0]["checked_at"], "checks": checks,
            "links": links, "links_error": lerr, "triples": triples, "closure": closure}


@router.get("/pipeline")
def pipeline(refresh: bool = False) -> dict:
    hit = _cache.get("p")
    if hit and not refresh and time.time() - hit[0] < 60:
        return hit[1]
    v = _build()
    _cache["p"] = (time.time(), v)
    return v
