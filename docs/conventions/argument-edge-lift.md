# Warranted claim→claim edge lift (Regeneration R2)

The argument projection links first-class **Claims** with epistemic **edges**. Edges
come from two sources; this doc covers the second, added in 0.9.3:

1. **Study-level** `parent_relations` (builds-on/tests/refutes/alternative-to/motivates)
   — one claim per member study, edges between them.
2. **Investigation-level** `scientific_argument.claims[].relations[]` — authored,
   **warranted** claim→claim relations among the investigation's source-backed claims.

Before 0.9.3 the engine's own `diagnose` told authors to "author epistemic relations
in … investigation `scientific_argument` (claim→claim)," but the projection had **no
path** to lift them — a literature-grounded investigation whose claims were fully
related still read `edges: 0` (every claim stood alone → downstream impact 0 →
opportunity scores tied → the planner could not self-select). That is the Round-3
Wave-5 regeneration stall. This implements the missing lift.

## Authoring surface (input)

```yaml
scientific_argument:
  claims:
    - id: C1
      statement: "low-dose butyrate promotes Foxp3+ Treg induction in mouse naive CD4"
      cites: [arpaia2013]
    - id: C2
      statement: "high-dose butyrate induces T-bet/IFN-gamma in mouse CD4"
      cites: [kespohl2017]
      relations:
        - { to: C1, type: refutes, evidence: [kespohl2017] }   # evidence-backed
    - id: C3
      statement: "the in-vivo colitis outcome is protective and IL-10-mediated"
      cites: [chen2019]
      relations:
        - { to: C2, type: qualifies, provisional: true }        # explicitly provisional
```

- `relations[]` hangs off the **source** claim; `to` names the **target** claim by its
  authored `id` (or its content key). The relation `type` uses the epistemic vocabulary
  (supports / challenges / qualifies / refutes / depends_on / builds-on / mediates /
  explains / contrasts_with / generalizes / specializes / alternative-to …).
- `evidence: [ref, …]` — refs that must resolve to the investigation's `references[]`
  ids or a claim's `cites`.
- `provisional: true` — an explicit warrant for a relation not yet evidence-backed.

The canonical authored-edge block `argument.edges` is still supported and merges into the
**same** edge set (deduped by `(from, to, relation)`); `claims[].relations[]` is ergonomic
sugar that normalizes into it — the same relation authored both ways yields exactly one edge,
while two *distinct* relations between the same pair (e.g. `supports` + `generalizes`, which
share the coarse type `support`) survive as two edges. An unknown relation string is admitted
(the warrant gate still applies) with coarse type `relates`, and its authored `relation` string
is preserved for provenance — the vocabulary is intentionally open/extensible.

A self-relation (`to` == the owning claim) is **not** a consequential edge and is dropped — a
self-edge would score impact and break the tie vacuously.

## Output

Each admitted edge: `{from, to, type, relation, warrant, evidence?, derived, source}`.
`warrant` is **`evidence`** (carries the resolved `evidence` refs) or **`provisional`**
(no evidence) — the two stay visibly distinct; a provisional edge is never laundered as
evidence-backed. An evidence-backed edge wins over a provisional one for the same triple.

## Warrant gate (authority boundary — the load-bearing invariant)

An edge is admitted **only** when the relation carries **(i)** a resolvable evidence ref,
**or (ii)** an explicit `provisional` flag. Otherwise it is **rejected**, never silently
admitted. Specifically, the lift **conjures nothing**:

- a relation with neither evidence nor `provisional` → **rejected**
- **any** dangling evidence ref (even one among several that resolve) → the **whole relation rejected**
  (never admitted on the resolvable subset with the dangling ref silently dropped)
- a **dangling** target claim → **rejected**
- a **self-relation** (`to` == the owning claim) → **rejected**
- **prose** (`revised_from`, `competing_frameworks[].relation`, "see C1" cross-refs) → **no edges**
- **co-citation** (two claims sharing `cites`) → **no edges** (density ≠ relation)
- an investigation with no structured warranted relations → **`edges: 0`** (honest)

The engine ships the **capability**; whether an investigation's graph actually connects is
the investigator's warranted authoring to do as its science.

## Acceptance tests

`tests/test_argument_edge_lift.py` — positive lift (evidence + provisional), the full warrant
gate, each over-correction control above, and single-canonical/no-double-count across surfaces.
End-to-end: a fresh fixture with warranted relations lifts edges and **breaks the tied
opportunity scores** (impact/discriminate become non-zero, top action becomes self-selectable);
the frozen no-relation state stays `edges: 0`.
