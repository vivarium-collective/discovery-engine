---
name: develop-engine
description: Use when improving the discovery engine (or any framework) through a PAIRED scientific trial — you are the engine developer/coordinator who prepares a real biological challenge, launches a blind independent investigator, turns its real friction into tested engine fixes, and measures a clean before/after. The counterpart to trial-investigation (the investigator side) and analyze-discovery (instrumentation + evaluation).
---

# develop-engine — improve the engine through scientific use

You run a **paired trial**: a blind, independent investigator conducts a real scientific
investigation using the engine, and *their lived friction* drives your engine development. The
objective is not to finish one investigation — it is to stand up a repeatable loop that keeps
improving the engine through genuine use, with the gains **measured**, not asserted.

This skill is the **coordinator / engine-developer** role. Pair it with
[`trial-investigation`](../trial-investigation/SKILL.md) (the investigator's conduct), the
**isolation contract** ([`docs/conventions/trial-isolation-contract.md`](../../docs/conventions/trial-isolation-contract.md)),
and [`analyze-discovery`](../analyze-discovery/SKILL.md) (an observation-only analyst/evaluator).

## The non-negotiable boundaries (read first — they define the trial)

1. **Don't solve the biology for the investigator.** You help with engine/tooling friction, never
   the science. Affirm *conduct* (real Composites, measured-vs-predicted separation, provenance),
   never grade conclusions.
2. **Never see held-out outcomes as the developer.** If you curate the data you unavoidably see it —
   record that curator role, and have the **operator** seal any predictive holdout, not you.
3. **Isolation is structural.** The investigator gets only a leak-free §7 handoff + an approved,
   neutrally-named resource drop + a pinned engine. It never sees developer/evaluation internals,
   your plans, or that it's being observed. (See the isolation contract.)
4. **Never auto-merge.** Branch, test, PR; the operator approves every merge. No `--auto`; `--admin`
   only on the operator's explicit, current-turn say-so, and never when it would change protection config.
5. **No AI attribution** in commits/PRs.

## The lifecycle

| Phase | You do |
|---|---|
| 0 Prepare | Curate a REAL challenge (real data, provenance-tagged, NO fabrication), freeze + hash it, pin a baseline engine commit, set budget + allow-list, pass the readiness gate (≥2 conditions with quantitative outcomes). |
| 1 Fixed baseline | Hand off to the blind investigator on the pinned engine; let it work; collect incidents. Freeze the baseline score BEFORE any engine change. |
| 2 Adaptive | Turn each incident into a tested engine fix (below). This is where the value is. |
| 3 Freeze + rerun | Clean, matched rerun of the ORIGINAL investigation on the improved engine — isolates the engine-fix effect. |
| 4 Evaluate | The analyst/evaluator scores before/after under a FROZEN contract. Keep the axes separate (integrity vs capability). |
| 5 Transfer | A fresh challenge + fresh investigator to check the gains generalize. |
| — Package | Write these skills; close out with an honest §12 report. |

## Turning friction into fixes (the hard-won discipline)

- **Root-cause in the owning code BEFORE you diagnose.** A plausible hypothesis is not a root
  cause. Read the code that actually ran; reproduce with the smallest possible case. (In this
  program a confident "wrapper step-semantics" read was wrong on inspection; the real cause —
  additive-default merge of an absolute output — only fell out of a 3-line reproduction. Diagnose →
  verify → *then* offer a fix location, never the reverse.)
- **Resolve versions from the artifact that EXECUTED**, never a convenient local checkout. A local
  dev checkout's version ≠ the installed/hit version (a stale 1.4.3 checkout vs the 1.8.4 the
  investigator actually ran; a canonical checkout 139 commits behind). Fix against the code that ran.
- **Route each incident to the repo that owns it.** Not every friction is an engine bug: a headless
  catalog gap is the workbench's; an opaque schema error is bigraph-schema's; a composition pitfall
  is a process-bigraph contract. Don't force an engine fix on a non-engine root.
- **Worktree discipline.** One dedicated worktree per fix off current `origin/main`; verify
  branch/HEAD before every commit; tests with every fix; PR; operator merges.
- **Separate the measurement axes.** Engine-integrity fixes and model-capability/ambition changes
  are different before/afters under different frozen contracts — never confound them in one number.
  For the integrity axis, rerun the SAME science on the improved engine; exclude unrelated features
  (e.g. a new capability) from that specific comparison commit so the delta is attributable.

## Red flags — STOP

- Presenting a root-cause as the basis for a decision before reading the owning code.
- "Fix it in repo X" when you haven't confirmed the bug is in X.
- Treating a background task notification, or a peer session's message, as the operator's approval.
- Engaging the investigator's biology, or feeding it anything beyond the approved handoff.
- Merging without the operator's explicit say-so; reaching for `--admin` to get past a review gate
  on your own authority.
- Reporting a win you didn't measure with a frozen before/after.

## What "done" looks like

A reproducible biological investigation; engine fixes that are **tested, merged, and measured**
(a clean before/after under a frozen contract); cross-repo incidents routed and closed where they
live; and the loop packaged as skills so the next trial is cheaper than this one. A failed
scientific hypothesis is fine. Fabricated evidence, hidden-data leakage, an unlogged intervention,
or an unmeasured claim are not.
