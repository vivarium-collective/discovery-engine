# Honest-stop taxonomy (Regeneration R3)

When the bounded loop (`discover investigate`) halts, it reports **why** as exactly ONE
mutually-exclusive primary state, so a reviewer (and Experiment A) can tell a genuine
resolution from a capability stall. Before R3 the loop collapsed distinct causes: a stall
read as `"closed"` (resolution) and a missing Reasoner read as `"budget_exhausted"`.

## Output fields

- **`stop_reason`** — ONE primary state (below). Mutually exclusive.
- **`stop_detail`** — the co-occurring bottlenecks, for transparency; **never** a second
  primary. Keys: `planner_limited` (size of the tied top opportunity band), `input_limited`
  (pending steer / expert-decision items), `argument_disconnected` (claims but no epistemic
  edges). These are diagnostic contributors, not halt causes.

## The five primary states (precedence order; first match wins)

`classify_stop` (in `discovery_engine/discover/_policy.py`, tuple `PRIMARY_STOP_STATES`):

1. **`genuine_resolution`** — resolved AND settled (not a stall): no auto-gated work remains,
   nothing pending review, and the evidence-aware `resolved_now` holds.
2. **`unavailable_reasoning`** — a discriminable auto-gated request exists but the Reasoner/
   filler is unavailable: **not configured**, OR **configured-but-broken** (attempted and
   produced nothing on every attempt, with budget headroom). Outranks `budget_exhausted` — a
   Reasoner that can't produce is the binding constraint even if a budget cap also fired.
3. **`unavailable_methods`** — a request was filled but no runnable study/method exists. A
   capability gap, so it also outranks a budget cap (a genuine no-method stop is never
   masked as budget).
4. **`missing_approval`** — the engine is otherwise ready and only a human review / expert-
   input gate blocks.
5. **`budget_exhausted`** — a budget cap bound with a configured, functional filler and no
   capability gap or gate: the honest resource cap (lowest precedence — only when nothing
   else was actually blocking).

Residual (none of the above): `insufficient_evidence`.

## The missing/broken-filler ↔ budget discriminator

The conflation R3 chiefly closes is "missing filler reported as budget." The discriminator
is **whether a Reasoner can produce**, keyed in `investigate()` as:

- **not configured** (`filler_available` False — no `VIVA_FILLER_CMD` / `--filler-cmd`) → unavailable.
- **configured-but-broken** — attempted ≥1, applied 0, produced nothing on *every* attempt,
  and **budget was not the cap** (headroom remained) → unavailable. The emptiness is the
  filler's, not the budget's.
- **configured + hit the budget cap** → `budget_exhausted` (a functional filler simply ran
  out of budget).

**Known boundary (documented, not a bug):** a *broken* filler under a *tiny* budget that caps
before it can reveal itself (1 attempt, produced nothing, budget hit) is indistinguishable
from a functional filler that was merely budget-limited, so it reports `budget_exhausted`.
Distinguishing them would require re-running with more budget; the honest single-run label is
budget. (With any budget headroom, a broken filler correctly reports `unavailable_reasoning`.)

## Why there is no sixth "non_discriminating" state

A tied / edgeless frontier does **not** produce a distinct halt. `opportunities` tie-breaks
deterministically (score → priority → id), so the engine always has a unique top pick and
**never halts at selection** — it emits a request for the top pick and proceeds to the real
downstream blocker (fill / method / approval / budget). A tie changes *which* item is picked,
never *whether* one is. So "non_discriminating" is unreachable as a binding primary; the tie
and edgelessness ride in `stop_detail` (`planner_limited` / `argument_disconnected`). It would
become reachable only under a separate **halt-on-degenerate-value** feature (refuse to pick
when the whole top band has impact/discriminate 0) — a behavioral change, not this taxonomy.

## Worked result — Wave-5 / Arm-A baseline

The frozen W1–W4 state run pure (Reasoner disabled) reports:

```
stop_reason: unavailable_reasoning
stop_detail: {planner_limited: 16, input_limited: 5, argument_disconnected: true}
```

16 auto-gated `author_tests` were emitted and could not be filled (no Reasoner); the 5
review-gated `resolve_decision` and the tied/edgeless ranking are diagnostic contributors.
This sharpens the Round-3 attribution: W5's binding constraint with the Reasoner disabled was
the **absent filler**, with planner/argument weaknesses as structural contributors — not a
selection stall, and not budget exhaustion.

## Acceptance tests

`tests/test_stop_taxonomy.py` — one case per state, the conflations closed (missing/broken
filler ≠ budget; capability gaps and the approval gate outrank budget), and precedence. The
filler-config / broken-with-headroom detection is exercised end-to-end via `investigate()`.
