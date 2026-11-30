"""analyze-discovery CLI — the Agent-3 analyst entrypoint.

Observation-only commands over a paired-trial tree. These wrap the trials/ library and are
what the `analyze-discovery` skill invokes.

    python -m discovery_engine.trials.cli status      <trial_root> [--json] [--engine-repo DIR]
    python -m discovery_engine.trials.cli trajectory  <investigation_dir> [--json]
    python -m discovery_engine.trials.cli science     <investigation_dir> [--json]
    python -m discovery_engine.trials.cli tracker     <trial_root> --investigation <dir> --out FILE.html
    python -m discovery_engine.trials.cli report      <trial_root> [--investigation DIR] [--html FILE] [--json]
    python -m discovery_engine.trials.cli export      <trial_root> --investigation <dir> [--out-dir DIR]
    python -m discovery_engine.trials.cli evaluate    <investigation_dir> [--json] [--evaluation-mode MODE]
    python -m discovery_engine.trials.cli provenance  <trial_root> [--engine-repo DIR]

The `tracker` verb writes the live HTML dashboard (event timeline + all fields); `export`
writes the paper results bundle + derived figures. Both outputs belong in the trial tree,
not this repo. All verbs are observation-only and reusable across any trial.
"""
from __future__ import annotations

import argparse
import json
import sys

from discovery_engine.trials.attribution import (attribute_event, link_development_chains,
                                                 participation_summary)
from discovery_engine.trials.evaluate import evaluate
from discovery_engine.trials.export import (build_results_export, render_ambition_svg,
                                            render_pi1_svg, render_results_md)
from discovery_engine.trials.manifest import audit_provenance, load_trial_manifest
from discovery_engine.trials.report import build_report_data, render_dashboard_html
from discovery_engine.trials.scientific_state import scientific_state
from discovery_engine.trials.status import trial_status
from discovery_engine.trials.tracker import build_tracker_data, render_tracker_html
from discovery_engine.trials.trajectory import reconstruct_trajectory


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="analyze-discovery",
                                 description="Agent-3 discovery-trial instrumentation (read-only).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="trial-wide operator rollup")
    p_st.add_argument("trial_root")
    p_st.add_argument("--json", action="store_true")
    p_st.add_argument("--engine-repo", default=None)

    p_tr = sub.add_parser("trajectory", help="reconstruct one investigation's causal trajectory")
    p_tr.add_argument("investigation_dir")
    p_tr.add_argument("--json", action="store_true")

    p_sc = sub.add_parser("science", help="snapshot an investigation's authored scientific/epistemic state")
    p_sc.add_argument("investigation_dir")
    p_sc.add_argument("--json", action="store_true")

    p_trk = sub.add_parser("tracker", help="detailed local analysis platform: event stream + accumulation + all fields")
    p_trk.add_argument("trial_root")
    p_trk.add_argument("--investigation", required=True)
    p_trk.add_argument("--workspace", default=None)
    p_trk.add_argument("--engine-repo", default=None, help="discovery-engine repo to fold in engine commits")
    p_trk.add_argument("--engine-since", default=None, help="engine rev range start (<since>..origin/main); default = recent origin/main")
    p_trk.add_argument("--out", required=True, help="local .html path to write")
    p_trk.add_argument("--refresh", type=int, default=0, help="auto-refresh seconds (0 = off)")
    p_trk.add_argument("--json", action="store_true")

    p_at = sub.add_parser("attribute", help="G2: engine-participation taxonomy + attribution coverage + "
                                            "incident->reproduction->fix/release chains (honest; unknowns kept)")
    p_at.add_argument("trial_root")
    p_at.add_argument("--investigation", required=True)
    p_at.add_argument("--workspace", default=None)
    p_at.add_argument("--engine-repo", default=None)
    p_at.add_argument("--engine-since", default=None)
    p_at.add_argument("--json", action="store_true")

    p_rep = sub.add_parser("report", help="reproducible progress dashboard (HTML or JSON) from live state")
    p_rep.add_argument("trial_root")
    p_rep.add_argument("--investigation", default=None)
    p_rep.add_argument("--engine-repo", default=None)
    p_rep.add_argument("--html", default=None, help="write the dashboard HTML to this path")
    p_rep.add_argument("--json", action="store_true", help="print the snapshot data as JSON")

    p_exp = sub.add_parser("export", help="consolidated results bundle (JSON + markdown) for paper write-up")
    p_exp.add_argument("trial_root")
    p_exp.add_argument("--investigation", required=True)
    p_exp.add_argument("--engine-repo", default=None)
    p_exp.add_argument("--out-dir", default=None, help="dir for paper-results.{json,md} (default: <trial_root>/evaluation/results)")
    p_exp.add_argument("--json", action="store_true")

    p_ev = sub.add_parser("evaluate", help="formal evaluation (integrity gates; held-out + comparison when available)")
    p_ev.add_argument("investigation_dir")
    p_ev.add_argument("--json", action="store_true")
    p_ev.add_argument("--evaluation-mode", default="literature_grounded_first")

    p_pr = sub.add_parser("provenance", help="audit the trial manifest's engine-version provenance")
    p_pr.add_argument("trial_root")
    p_pr.add_argument("--engine-repo", default=None)

    args = ap.parse_args(argv)

    if args.cmd == "status":
        st = trial_status(args.trial_root, engine_repo=args.engine_repo)
        print(json.dumps(st.to_dict(), indent=2, default=str) if args.json else st.render())
        return 0 if st.provenance.ok else 2

    if args.cmd == "trajectory":
        traj = reconstruct_trajectory(args.investigation_dir)
        if args.json:
            print(traj.to_json())
        else:
            cs = traj.cycle_summary()
            print(f"{traj.investigation}: {cs['n_transitions']} transitions / {cs['n_cycles']} cycles")
            print(f"  by_status: {cs['by_status']}  by_kind: {cs['by_kind']}")
            print(f"  closure: {cs['closure_states']}  missing: {traj.coverage.missing}")
            if traj.coverage.lineage_gaps:
                print(f"  LINEAGE GAPS: {traj.coverage.lineage_gaps}")
        return 0

    if args.cmd == "science":
        st = scientific_state(args.investigation_dir)
        if args.json:
            print(json.dumps(st.to_dict(), indent=2, default=str))
        else:
            print(st.render())
        return 0

    if args.cmd == "tracker":
        import pathlib
        data = build_tracker_data(args.trial_root, args.investigation, workspace_root=args.workspace,
                                  engine_repo=args.engine_repo, engine_since=args.engine_since)
        if args.json:
            print(json.dumps(data, indent=2, default=str))
            return 0
        html_str = render_tracker_html(data, refresh_seconds=args.refresh)
        out = pathlib.Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html_str, encoding="utf-8")
        print(f"wrote tracker: {out}  ({data['counts']['events']} events, "
              f"{data['counts']['studies']} studies)")
        return 0

    if args.cmd == "attribute":
        import re
        data = build_tracker_data(args.trial_root, args.investigation, workspace_root=args.workspace,
                                  engine_repo=args.engine_repo, engine_since=args.engine_since)
        events = data["events"]

        def _items(kind):
            out = []
            for e in events:
                if e.get("kind") == kind:
                    txt = " ".join(str(e.get(k, "")) for k in ("op", "summary", "body", "detail", "files"))
                    m = re.search(r"(?:INC|TRACE)-\d+", txt)
                    out.append({"id": m.group(0) if m else e.get("op"), "title": e.get("summary", ""), "body": txt})
            return out

        summ = participation_summary(events)
        chains = link_development_chains(_items("incident"), _items("trace"))
        covs = [attribute_event(e)["coverage"]["ratio"] for e in events]
        avg = round(sum(covs) / len(covs), 3) if covs else 0.0
        if args.json:
            print(json.dumps({"participation": summ, "attribution_coverage_avg": avg,
                              "development_chains": chains}, indent=2, default=str))
            return 0
        print("ENGINE PARTICIPATION (Supported/Guided/Driven/Regenerative; unknown reported separately)")
        print("  " + summ["headline"])
        print("  counts: " + ", ".join(f"{k}={v}" for k, v in summ["counts"].items()))
        print(f"\nATTRIBUTION COVERAGE: avg {avg:.0%} of the 6-group schema populated over {len(events)} events")
        print("  (low coverage IS the finding — the gaps drive the A1.* handoffs; every unknown carries a reason)")
        print("\nDEVELOPMENT CHAINS (incident -> reproduction -> fix/release; unknowns not invented):")
        for c in chains:
            rp = c["reproduction"] if isinstance(c["reproduction"], list) else "—"
            fr = c["fix_release"] if isinstance(c["fix_release"], list) else "—"
            print(f"  {c['incident']}: reproduction={rp} fix={fr} adoption=unknown blocked_time=unknown")
        return 0

    if args.cmd == "report":
        data = build_report_data(args.trial_root, args.investigation, engine_repo=args.engine_repo)
        if args.json:
            print(json.dumps(data, indent=2, default=str))
        html_str = render_dashboard_html(data)
        if args.html:
            import pathlib
            pathlib.Path(args.html).write_text(html_str, encoding="utf-8")
            print(f"wrote dashboard: {args.html}")
        elif not args.json:
            print(html_str)
        return 0

    if args.cmd == "export":
        import pathlib
        data = build_results_export(args.trial_root, args.investigation, engine_repo=args.engine_repo)
        if args.json:
            print(json.dumps(data, indent=2, default=str))
            return 0
        out = pathlib.Path(args.out_dir) if args.out_dir else pathlib.Path(args.trial_root) / "evaluation" / "results"
        out.mkdir(parents=True, exist_ok=True)
        (out / "paper-results.json").write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        (out / "paper-results.md").write_text(render_results_md(data), encoding="utf-8")
        (out / "fig-ambition-progression.svg").write_text(render_ambition_svg(data), encoding="utf-8")
        (out / "fig-pi1-engine-fix.svg").write_text(render_pi1_svg(data), encoding="utf-8")
        print(f"wrote {out/'paper-results.json'}\nwrote {out/'paper-results.md'}\n"
              f"wrote {out/'fig-ambition-progression.svg'}\nwrote {out/'fig-pi1-engine-fix.svg'}")
        return 0

    if args.cmd == "evaluate":
        rep = evaluate(args.investigation_dir, evaluation_mode=args.evaluation_mode)
        print(json.dumps(rep.to_dict(), indent=2, default=str) if args.json else rep.render())
        return 0 if rep.integrity_ok else 2

    if args.cmd == "provenance":
        m = load_trial_manifest(args.trial_root)
        import pathlib
        repo = args.engine_repo or str(pathlib.Path(__file__).resolve().parents[2])
        a = audit_provenance(m, repo)
        print(json.dumps(a.to_dict(), indent=2))
        return 0 if a.ok else 2

    return 1


if __name__ == "__main__":
    sys.exit(main())
