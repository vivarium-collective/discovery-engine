"""E1.5: turn graded runs into finding skeletons.

A code-graded arm's verdict never reaches the competing hypotheses until a finding
cites it; ``populate-observations`` only fills findings that already exist. This
derives a finding SKELETON for each graded arm with no finding — deterministically,
carrying only the measured numbers (never authored):
``evidence.{from_test, measure, observed, params}`` and ``provenance.run_ids`` (plus
``variant`` when the run names one). The interpreting *statement* is authored
separately via ``interpret_finding`` (review) — the filler never writes the numbers.

Pure; AI-free; reads declared fields only. Idempotent: a graded (run, test) pair a
finding already cites yields no skeleton, and the skeleton id is content-addressed so
re-deriving is stable.
"""
from __future__ import annotations

import hashlib
from typing import Any


def _as_list(x: Any) -> list:
    return x if isinstance(x, list) else ([] if x is None else [x])


def _measure_field(test: Any) -> str | None:
    """A behavior test's ``measure.field`` (the observable the grade is on), if declared."""
    if isinstance(test, dict):
        m = test.get("measure")
        if isinstance(m, dict) and isinstance(m.get("field"), str) and m["field"].strip():
            return m["field"].strip()
    return None


def skeleton_id(study: str, test: str, run: str) -> str:
    """A stable, content-addressed id for a (study, test, run) skeleton — so a second
    derivation produces the same id and the writer never duplicates it."""
    h = hashlib.sha1(f"{study}|{test}|{run}".encode()).hexdigest()[:10]
    return f"f:{h}"


def finding_skeletons(study_spec: dict) -> list[dict]:
    """Finding skeletons for every code-graded arm this study has not yet interpreted.

    One skeleton per (run, PASS/FAIL code-graded test) pair that no finding cites —
    neither by ``evidence.from_test`` nor by ``provenance.run_ids`` (the same
    interpreted-ness test as :func:`graded_runs_without_finding`). Each carries the
    measured numbers only:

        {id, evidence: {from_test, measure, observed, params, variant?},
         provenance: {run_ids: [run]}}

    No ``statement`` / ``status`` — those are authored later via ``interpret_finding``.
    """
    spec = study_spec or {}
    slug = str(spec.get("name") or spec.get("slug") or "")

    interpreted_tests: set = set()
    interpreted_runs: set = set()
    for f in spec.get("findings") or []:
        if not isinstance(f, dict):
            continue
        ev = f.get("evidence") if isinstance(f.get("evidence"), dict) else {}
        if ev.get("from_test"):
            interpreted_tests.add(ev["from_test"])
        prov = f.get("provenance") if isinstance(f.get("provenance"), dict) else {}
        for rid in _as_list(prov.get("run_ids")):
            interpreted_runs.add(str(rid))

    tests_by_name = {t.get("name"): t for t in spec.get("behavior_tests") or []
                     if isinstance(t, dict) and t.get("name")}

    out: list[dict] = []
    seen: set = set()
    for r in spec.get("runs") or []:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("name") or r.get("run_id") or "")
        if not rid or rid in interpreted_runs:
            continue
        params = r.get("params") if isinstance(r.get("params"), dict) else {}
        for tn, ent in (r.get("computed_outcomes") or {}).items():
            if not isinstance(ent, dict):
                continue
            if ent.get("evaluated_by") != "code" or ent.get("result") not in ("PASS", "FAIL"):
                continue                               # only a settled code verdict is a finding
            if ent.get("measured_value") is None:
                continue                               # no number to carry
            if tn in interpreted_tests:
                continue                               # a finding already interprets this test
            sid = skeleton_id(slug, tn, rid)
            if sid in seen:
                continue
            seen.add(sid)
            evidence: dict = {
                "from_test": tn,
                "measure": _measure_field(tests_by_name.get(tn)) or tn,
                "observed": ent["measured_value"],
                "params": dict(params),
            }
            if r.get("variant"):
                evidence["variant"] = r["variant"]
            out.append({"id": sid, "evidence": evidence, "provenance": {"run_ids": [rid]}})
    return out


def materialize_finding_skeletons(study_path, *, store=None) -> list[str]:
    """Append the derived skeletons onto a study.yaml's ``findings`` — deterministic,
    comment-preserving, idempotent (a skeleton whose id is already present is skipped,
    so a second call writes nothing). Reads + writes route through ``store`` (the
    filesystem :class:`~discovery_engine.store.LocalStore` by default). Returns the ids
    of the newly-written skeletons.
    """
    from io import StringIO
    from pathlib import Path
    from discovery_engine.store import default_store
    from discovery_engine.study import io as study_io

    store = store or default_store()
    sp = Path(study_path)
    if not store.exists(sp):
        return []
    y = study_io._roundtrip_yaml()
    doc = y.load(store.read_text(sp))
    skeletons = finding_skeletons(doc)
    if not skeletons:
        return []
    if not isinstance(doc.get("findings"), list):
        doc["findings"] = []
    have = {f.get("id") for f in doc["findings"] if isinstance(f, dict)}
    written: list[str] = []
    for skel in skeletons:
        if skel["id"] in have:
            continue                           # idempotent: never duplicate a skeleton
        doc["findings"].append(skel)
        have.add(skel["id"])
        written.append(skel["id"])
    if not written:
        return []
    buf = StringIO()
    y.dump(doc, buf)
    store.atomic_write(sp, buf.getvalue())
    return written
