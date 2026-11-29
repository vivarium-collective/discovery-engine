"""analyze-discovery CLI — the Agent-3 analyst entrypoint.

Observation-only commands over a paired-trial tree. These wrap the trials/ library and are
what the `analyze-discovery` skill invokes.

    python -m discovery_engine.trials.cli status      <trial_root> [--json] [--engine-repo DIR]
    python -m discovery_engine.trials.cli trajectory  <investigation_dir> [--json]
    python -m discovery_engine.trials.cli provenance   <trial_root> [--engine-repo DIR]
"""
from __future__ import annotations

import argparse
import json
import sys

from discovery_engine.trials.evaluate import evaluate
from discovery_engine.trials.manifest import audit_provenance, load_trial_manifest
from discovery_engine.trials.scientific_state import scientific_state
from discovery_engine.trials.status import trial_status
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
