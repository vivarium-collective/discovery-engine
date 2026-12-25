"""Execute the engine's canonical, budgeted experiment plan using native Process Bigraphs.

Optional backend: no native or compiler imports until invoked. The trusted
model binder resolves each canonical spec and replicate to a concrete
NativePlan; this adapter does not invent parameters, compare hypotheses or
pretend that a simulated reference is an empirical observation.
"""
from __future__ import annotations
from pathlib import Path
from hashlib import sha256
import csv,json,math,time

def _canon(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)

def _digest(path):
    h=sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

def _record_id(spec,replicate,readout_id):
    # prediction refs are consumers, not distinct physical effects.
    deterministic={k:v for k,v in spec.items() if k not in ("prediction_refs","replicates","cost")}
    return sha256(_canon([deterministic,replicate,readout_id]).encode()).hexdigest()

def execute_native_batch(planned, *, host, bind, output_dir, readout=None, readout_id="scalar-last-row/v1"):
    """Materialize only reserved canonical runs, one per declared replicate.

    Reject incomplete/partial/blocked plans (no fabricated controls). Bind
    returns a NativePlan with template_id equal to the canonical spec.model.
    Results carry actual native receipt identity and artifact hashes; exact
    completed records resume without execution, provided all evidence hashes
    still match. A changed readout is a distinct record. The caller is
    responsible for validating its scientific model/parameter binding and
    marking reference measurement authority (simulation is not empirical).
    """
    from process_bigraph.native import execute
    from discovery_engine.phases.experiment_plan import canonical_run_spec
    allocation=planned["allocation"]
    if not planned["validation"]["complete"] or planned.get("stop") or allocation["partial"]:
        raise ValueError("native experiment plan is blocked or incomplete")
    if allocation.get("reused") or allocation.get("already_complete"):
        raise ValueError("resolve planner reuse to artifact records before native execution")
    root=Path(output_dir).resolve();root.mkdir(parents=True,exist_ok=True)
    rows=[]
    for spec in allocation["reserved"]:
        if canonical_run_spec(spec)["spec_id"]!=spec["spec_id"]:
            raise ValueError("canonical spec identity mismatch")
        for rep in spec.get("replicates") or [None]:
            record_id=_record_id(spec,rep,readout_id)
            directory=root/record_id;directory.mkdir(exist_ok=True)
            record_file=directory/"record.json";native_dir=directory/"native"
            receipt_file=native_dir/"plan-receipt.json";trajectory=native_dir/"trajectory.csv"
            if record_file.exists():
                r=json.loads(record_file.read_text())
                if r.get("record_id")!=record_id or r.get("receipt_sha256")!=_digest(receipt_file):
                    raise ValueError("cached native receipt identity mismatch")
                receipt=json.loads(receipt_file.read_text())
                if receipt.get("status")!="completed" or receipt.get("trajectory_sha256")!=_digest(trajectory):
                    raise ValueError("cached native trajectory integrity")
                for label,meta in receipt["snapshots"].items():
                    if meta["sha256"]!=_digest(native_dir/f"snapshot-{label}.bin"):raise ValueError("cached native snapshot integrity")
                if receipt.get("template_id")!=spec["model"] or receipt.get("execution_id")!=r["execution_id"] or receipt.get("host_sha256")!=_digest(host):
                    raise ValueError("cached native plan identity mismatch")
                rows.append({**r,"prediction_refs":spec["prediction_refs"],"reused":True})
                continue
            start=time.perf_counter()
            native_plan=bind(spec,rep,directory/"assets")
            elapsed_bind=time.perf_counter()-start
            if native_plan.template_id!=spec["model"]:raise ValueError("native plan/template does not match canonical model")
            start=time.perf_counter()
            execute(host,native_plan,native_dir)
            elapsed_execute=time.perf_counter()-start
            receipt=json.loads(receipt_file.read_text())
            if receipt["status"]!="completed":raise RuntimeError("native experiment failed")
            with trajectory.open() as f:trace=list(csv.DictReader(f))
            if len(trace)!=native_plan.blocks or int(trace[-1]["ticks"])!=native_plan.blocks*native_plan.block_ticks:
                raise ValueError("native experiment incomplete horizon")
            measured={k:float(v) for k,v in trace[-1].items() if k!="ticks"}
            if readout is not None:measured.update(readout(native_plan,native_dir,trace))
            if spec["measure"] not in measured or any(not math.isfinite(float(v)) for v in measured.values()):
                raise ValueError("native experiment missing or nonfinite measurement")
            row={"record_id":record_id,"spec_id":spec["spec_id"],"model":spec["model"],
                "role":spec["role"],"intervention":spec["intervention"],"initial_state":spec["initial_state"],
                "replicate":rep,"prediction_refs":spec["prediction_refs"],"readout_id":readout_id,
                "measure":spec["measure"],"measurements":measured,"execution_id":receipt["execution_id"],
                "plan_id":receipt["plan_id"],"realization_id":receipt["realization_id"],
                "receipt_sha256":_digest(receipt_file),"trajectory_sha256":receipt["trajectory_sha256"],
                "snapshots":receipt["snapshots"],"transfer_metrics":receipt["transfer_metrics"],
                "bind_seconds":elapsed_bind,"execute_seconds":elapsed_execute,
                "artifact_dir":str(native_dir),"source_authority":"simulated","reused":False}
            temp=directory/"record.tmp";temp.write_text(json.dumps(row,indent=2,allow_nan=False));temp.replace(record_file)
            rows.append(row)
    return rows
