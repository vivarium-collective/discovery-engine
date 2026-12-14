"""P1 store-seam: the discovery cycle reads its inputs through a Store interface.

LocalStore (filesystem) is the default, so every existing caller is unchanged; an
alternative backend implements the same surface and the cycle code is none the wiser.
This first slice covers the READ path — load_cycle_inputs + _load_runs_by_study.
"""
from __future__ import annotations

from discovery_engine.store import Store, LocalStore, default_store
from discovery_engine.discover.cycle import load_cycle_inputs, _load_runs_by_study


class _FakeStore:
    """An in-memory Store double — proves the cycle reads through the seam, not disk."""

    def __init__(self, yamls: dict, runs: dict | None = None, runlog: dict | None = None):
        self.yamls, self.runs, self.runlog = yamls, runs or {}, runlog or {}
        self.reads: list[str] = []

    def exists(self, path):
        return str(path) in self.yamls or str(path) in self.runs

    def read_yaml(self, path):
        self.reads.append(str(path))
        return self.yamls.get(str(path), {})

    def read_yaml_mapping(self, path):
        self.reads.append(str(path))
        return self.yamls.get(str(path), {})

    def list_runs(self, db_path):
        return self.runs.get(str(db_path), [])

    def runs_from_runlog(self, runlog_path, slugs):
        return {s: self.runlog[s] for s in slugs if s in self.runlog}


def test_localstore_satisfies_the_store_protocol():
    assert isinstance(LocalStore(), Store)
    assert isinstance(default_store(), LocalStore)


def test_load_cycle_inputs_reads_specs_through_the_store():
    inv = "ws/investigations/demo/investigation.yaml"
    sp = "ws/studies/colony/study.yaml"
    fake = _FakeStore({inv: {"members": ["colony"]}, sp: {"name": "colony", "x": 1}})
    inv_path, inv_spec, studies = load_cycle_inputs("ws", "demo", store=fake)
    assert inv_spec == {"members": ["colony"]}
    assert studies == {"colony": {"name": "colony", "x": 1}}
    # the investigation spec AND the member study were pulled from the injected store
    assert str(inv_path) in fake.reads and sp in fake.reads


def test_load_cycle_inputs_skips_a_member_absent_from_the_store():
    inv = "ws/investigations/demo/investigation.yaml"
    fake = _FakeStore({inv: {"members": ["colony", "ghost"]},
                       "ws/studies/colony/study.yaml": {"name": "colony"}})
    _, _, studies = load_cycle_inputs("ws", "demo", store=fake)
    assert set(studies) == {"colony"}        # ghost (no spec in the store) is skipped


def test_load_runs_by_study_reads_runs_through_the_store():
    db = "ws/studies/colony/runs.db"
    fake = _FakeStore({}, runs={db: [{"run_id": "r1", "status": "complete"}]})
    runs = _load_runs_by_study(__import__("pathlib").Path("ws"), "demo", {"colony": {}}, store=fake)
    assert runs == {"colony": [{"run_id": "r1", "status": "complete"}]}


def test_load_runs_by_study_merges_runlog_only_runs():
    fake = _FakeStore({}, runs={}, runlog={"colony": [{"run_id": "rlog"}]})
    runs = _load_runs_by_study(__import__("pathlib").Path("ws"), "demo", {"colony": {}}, store=fake)
    assert runs["colony"] == [{"run_id": "rlog"}]


def test_localstore_read_yaml_round_trips_a_real_file(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("name: colony\nx: 2\n", encoding="utf-8")
    store = LocalStore()
    assert store.exists(p) and store.read_yaml(p) == {"name": "colony", "x": 2}
    assert store.exists(tmp_path / "missing.yaml") is False


# --- write path (apply_result routes its reads + writes through the store) ---

class _RecordingStore(LocalStore):
    """A LocalStore that records which paths it reads/writes — proves apply_result's
    reads and writes go through the seam, not straight to the filesystem."""

    def __init__(self):
        self.writes: list[str] = []
        self.text_reads: list[str] = []

    def read_text(self, path):
        self.text_reads.append(str(path))
        return super().read_text(path)

    def atomic_write(self, path, text):
        self.writes.append(str(path))
        super().atomic_write(path, text)


def _apply_ws(tmp_path):
    import yaml
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["s1"]}))
    (tmp_path / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump({
        "name": "s1", "findings": [{"id": "f1", "evidence": {"observed": 1.0, "from_test": "t"}}]}))
    return tmp_path


def test_apply_result_writes_through_the_injected_store(tmp_path):
    import yaml
    from discovery_engine.phases.generation import GenerationRequest, GenerationResult
    from discovery_engine.phases.generation_apply import apply_result
    ws = _apply_ws(tmp_path)
    store = _RecordingStore()
    req = GenerationRequest(kind="interpret_finding", target="claim:s1", produces="finding/v1",
                            gate="auto", provenance={"op": "synthesize"})
    res = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1", "statement": "an interpretation"})
    out = apply_result(req, res, ws_root=ws, inv_slug="demo", store=store)
    assert out["status"] == "applied"
    sp = str(ws / "studies" / "s1" / "study.yaml")
    assert sp in store.writes and sp in store.text_reads      # read + write went through the seam
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    assert s["findings"][0]["statement"] == "an interpretation"   # and it actually landed
