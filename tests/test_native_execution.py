import json,hashlib,sys,types
from pathlib import Path
from types import SimpleNamespace
import pytest
from discovery_engine.phases.experiment_plan import plan_experiments
from discovery_engine.integration.native_execution import execute_native_batch
# The native backend is an optional compiled kernel (process_bigraph.native) that
# is not installed in CI. This adapter only ever calls its execute(); inject a
# stub module to patch, so the orchestration logic under test runs without it.
native = sys.modules.setdefault("process_bigraph.native", types.ModuleType("process_bigraph.native"))
if not hasattr(native, "execute"):  # the adapter's lazy `from ... import execute` must resolve; tests patch it
    native.execute = None

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def test_canonical_native_execution_resume(tmp_path,monkeypatch):
    calls=[]
    host=tmp_path/"native-host";host.touch()
    def mock_execute(host,plan,output):
        calls.append(plan);output.mkdir(parents=True,exist_ok=True)
        trajectory=output/"trajectory.csv";trajectory.write_text("ticks,conversion\n5,0.1\n10,0.2\n")
        (output/"plan-receipt.json").write_text(json.dumps({"status":"completed","template_id":"t","plan_id":"p","execution_id":"e",
            "realization_id":"r","trajectory_sha256":sha(trajectory),"snapshots":{},"transfer_metrics":{},"host_sha256":sha(host)}))
        return trajectory
    monkeypatch.setattr(native,"execute",mock_execute)
    requests=[{"model":"t","intervention":iv,"measure":"conversion","seed":seed,"prediction_ref":ref}
              for iv in ({},{"gain":1}) for seed in (2,3) for ref in ("prediction-a","prediction-b")]
    planned=plan_experiments(requests,budget=4)
    binder=lambda spec,rep,path:SimpleNamespace(template_id="t",blocks=2,block_ticks=5)
    args={"host":host,"bind":binder,"output_dir":tmp_path/"artifacts"}
    rows=execute_native_batch(planned,**args);assert len(rows)==len(calls)==4
    assert all(len(r["prediction_refs"])==2 and r["source_authority"]=="simulated" for r in rows)
    again=execute_native_batch(planned,**args);assert len(calls)==4 and all(r["reused"] for r in again)
    with pytest.raises(ValueError,match="blocked"):
        execute_native_batch(plan_experiments(requests,budget=1),**args)
    path=Path(rows[0]["artifact_dir"])/"trajectory.csv";path.write_text("corrupted")
    with pytest.raises(ValueError,match="trajectory integrity"):execute_native_batch(planned,**args)

def test_wrong_template_rejected(tmp_path):
    host=tmp_path/"host";host.touch()
    req=[{"model":"t","intervention":iv,"measure":"conversion","seed":2} for iv in ({},{"gain":1})]
    plan=plan_experiments(req,budget=2)
    with pytest.raises(ValueError,match="does not match"):
        execute_native_batch(plan,host=host,bind=lambda *a:SimpleNamespace(template_id="wrong"),output_dir=tmp_path/"runs")
