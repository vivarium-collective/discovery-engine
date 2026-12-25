"""Increment 6 / Regenerative model search, Step 2 (Master Blueprint): the provider protocol.

A deterministic mechanism-library provider over the generation seam — interchangeable with the human
/ LLM fillers on identical inputs. Proofs:
  - it proposes a VALID hypothesis (statement + mechanism + a falsifiable prediction) from a small
    catalog, grounded in the MEASURED value (no invented numbers);
  - it is deterministic and reads only the trigger's declared fields;
  - as a `fill(request)`, it is a drop-in filler and abstains (None) exactly where an LLM would.
"""
from discovery_engine.phases.generation import GenerationRequest
from discovery_engine.phases.hypothesis_proposal import validate_hypothesis_proposal
from discovery_engine.phases.mechanism_library import (
    catalog_ids,
    mechanism_library_fill,
    propose_from_library,
)

_TRIGGER = {"study": "s1", "observable": "acetate_flux", "observed": 3.0, "kind": "anomaly"}


def test_proposes_a_valid_grounded_hypothesis():
    p = propose_from_library(_TRIGGER)
    validate_hypothesis_proposal(p)                      # a real hypothesis: statement+mechanism+prediction
    pred = p["predictions"][0]
    assert pred["observable"] == "acetate_flux" and pred["falsifier"]
    # the band is a tolerance around the MEASURED value (3.0 +/- 20%), never an invented number
    assert pred["expected"]["low"] <= 3.0 <= pred["expected"]["high"]
    assert p["provenance"]["by"] == "mechanism_library"


def test_selection_is_deterministic_and_catalog_driven():
    assert propose_from_library(_TRIGGER)["provenance"]["source"] == "overflow_feedback"  # flux -> overflow
    # a non-flux observable falls through to the generic catalog entry
    other = propose_from_library({**_TRIGGER, "observable": "ph_level"})
    assert other["provenance"]["source"] == "limiting_cofactor"
    assert catalog_ids() == ["overflow_feedback", "limiting_cofactor"]
    # same input -> same proposal id (deterministic)
    assert propose_from_library(_TRIGGER)["id"] == propose_from_library(_TRIGGER)["id"]


def test_abstains_without_a_measured_value():
    assert propose_from_library({"study": "s1", "observable": "x"}) is None    # no observed
    assert propose_from_library({"study": "s1", "observed": 1.0}) is None       # no observable
    assert propose_from_library({"observable": "x", "observed": True}) is None  # bool is not a measurement
    assert propose_from_library(None) is None


def test_fill_is_a_drop_in_seam_filler():
    req = GenerationRequest(kind="hypothesize", target="s1:acetate_flux",
                            produces="hypothesis_proposal/v1", provenance={"op": "hypothesize"},
                            context={"discrepancy": _TRIGGER})
    res = mechanism_library_fill(req)
    assert res is not None
    assert res.request_id == req.id                      # a well-formed seam result for THIS request
    validate_hypothesis_proposal(res.artifact)           # carrying a valid hypothesis proposal
    assert res.filler["kind"] == "mechanism_library"
    assert res.artifact["mechanism"]


def test_fill_declines_other_kinds_and_ungroundable_triggers():
    # a non-hypothesize kind -> decline (another provider handles it)
    assert mechanism_library_fill(GenerationRequest(
        kind="interpret_finding", target="claim:s1", produces="finding/v1",
        provenance={"op": "synthesize"}, context={"discrepancy": _TRIGGER})) is None
    # a hypothesize request whose trigger has no measured value -> abstain, like an LLM would
    assert mechanism_library_fill(GenerationRequest(
        kind="hypothesize", target="s1:x", produces="hypothesis_proposal/v1",
        provenance={"op": "hypothesize"}, context={"discrepancy": {"observable": "x"}})) is None
