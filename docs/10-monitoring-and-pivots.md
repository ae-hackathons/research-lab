# Monitoring and pivots

The lab watches its own work. **Detectors** read the records and raise **signals**. The director answers each signal with a **move**. This is how the lab drops incorrect experiments and corrects itself without waiting for the researcher, and how it avoids the opposite mistake of giving up on a good idea too early.

At the hackathon, dead-end detection was one line in the tracker's notes, "after two flat steps, tell the session to close the line", applied by hand once an hour. The tracker still caught real problems by reading files: a write-up that undercounted registered misses, and self-check probabilities quantized to 1.0000. In v2 those checks run every tick, and each one maps to a move.

## Signals

```json
{"id": "S118", "detector": "control-explains", "severity": "warn", "home": "asr",
 "target": "E031", "narrative": "N02", "claims": ["N02.C2"],
 "title": "Neutral line explains half the effect",
 "evidence": ["E031:c_minus_a = +0.16", "E031:b_minus_a = +0.31"],
 "suggested_move": "sharpen", "kind": "computed", "confidence": 1.0,
 "state": "open", "raised": "2026-12-16T09:40Z"}
```

- **Severity:** `info` (worth knowing), `warn` (act on it at the next steer), `bad` (act now; blocks further steps on the target).
- **Kind:** `computed` (a deterministic rule over facts and records) or `judged` (an LLM's reading, given with a confidence). Judged signals never trigger a drop alone: the critic must confirm them first.
- **States:** `open` → `acted` (a move was made), `dismissed` (with a reason, which feeds threshold tuning), or `escalated` (became a decision).

## Detectors

Every threshold below is a default; a home's `home.json` or a template can change it.

### Flawed experiment: the design failed, not the hypothesis

| Detector | Fires when | Default move |
|---|---|---|
| `validity-failed` | A validity check fails: the manipulation didn't take, or the scorer disagrees with known answers | repair; the verdict can only be INCONCLUSIVE |
| `floor-ceiling` | The primary metric is within 5% of its bound in any arm | repair: harder or easier items, another instrument |
| `control-explains` | The deciding control's effect is at least half the treatment's, or within its interval | sharpen |
| `underpowered` | The interval's half-width is larger than the registered effect size, or seeds disagree in sign (in results recorded after registration) | repair: more items or seeds, if the budget allows; otherwise park |
| `value-ties` | More than 20% of a continuous metric's values are identical | repair: re-score at full precision |
| `judge-unvalidated` | A claim rests on an LLM judge with no cited `instrument` validation, or agreement below 0.8 | block registration; run an `instrument` experiment first |
| `post-hoc` | A registered hypothesis rests on a result logged before registration, or the analysis script changed after registration | label the hypothesis post hoc; it can't be stronger than `weak` evidence |
| `leakage` | Training and test items overlap, or a probe sees its test labels (template-specific checks) | repair |
| `record-mismatch` | A number in prose (a page, transcript or paper) differs from the fact it should cite | fix the prose; `bad` if the prose is in a paper |
| `amendment-storm` | More than 5 amendments | split into new experiments |
| `hypothesis-sprawl` | An attempt to add a 5th hypothesis | split |

### Dead end: the direction is failing, not just the design

| Detector | Fires when | Default move |
|---|---|---|
| `dead-end` | Runner sessions or hours since anything about the experiment settled pass the home's `reroute` budget (3 sessions or 4 hours by default) | sharpen, repair or pivot once; past the budget again, park or drop |
| `kill-met` | The registered kill criterion is met | drop, after the steelman guard (below) |
| `flat-steps` | N consecutive steps (default 2) in which no claim moved and no hypothesis changed status | sharpen once; on a second firing, drop |
| `shrinking-effect` | The effect falls with each replication, seed or generation, and the latest interval includes zero | narrow, or drop |
| `no-transfer` | K generalization attempts failed (default 2) | narrow the claim's scope to where it held |
| `diminishing-returns` | Claim movement per GPU-hour over the narrative's last 3 experiments falls below a home threshold | stall choice for the narrative |
| `known-fail` | A new design matches a `fails` knowledge entry and names no new angle | block registration until it names one |
| `thesis-refuted` | A core claim becomes `refuted` | narrow the narrative, or drop it |

### Drift: the work is losing its connection to the goal

| Detector | Fires when | Default move |
|---|---|---|
| `orphan` | An experiment has no narrative and is not in the exploration pool, or a hypothesis names no claim | attach it, or close it |
| `exploration-expired` | An exploration's time limit passed without graduating | graduate or close, now |
| `narrative-stall` | No claim moved within the stall window | the stall choice ([05-narratives.md](05-narratives.md#the-completion-rule)) |
| `objective-drift` | Open work was born under an older objective version and hasn't been re-scored | re-score |
| `scope-drift` | Prose (a page, brief, story or paper) uses a quantifier or scope the ledger doesn't support: "every" where the ledger says "4 of 6", "registered" for a post hoc result, a model family outside the claim's scope | fix the prose; `bad` in a paper |
| `contradiction` | Two supported claims, in the same or different narratives, predict opposite outcomes in an overlapping scope | a connection (contradicts) and a hunch to resolve it |
| `duplicate-work` | Two experiments have near-identical designs and target the same claim | merge, or drop one |
| `directive-violation` | A plan or action conflicts with an active directive | block; `bad` |
| `attribution` | A narrative's core evidence comes mostly from external contributors | warn before the paper is drafted |

### Operations

| Detector | Fires when |
|---|---|
| `stale-record` | A runner's transcript shows results that never reached the experiment's card, beyond 30 minutes |
| `lease-expired` | A runner's lease expired, with or without jobs running |
| `idle-with-jobs` | An agent has been idle for more than an hour while its jobs run or wait |
| `job-failed`, `job-stuck` | A job failed, or sits in the queue far longer than usual |
| `over-cap` | GPUs in use exceed a cluster, home or lab cap |
| `budget-burn` | Projected spend at the current rate exceeds the narrative's or home's budget |
| `same-model-review` | A result passed review by the model that did the work, while the lab has another |
| `hand-edit` | An agent changed a record, the kit or the launcher without `lab.py`, so no check ran |

## Moves

| Move | What it does | Typical trigger |
|---|---|---|
| **continue** | Nothing changes. The signal is acknowledged, with a reason | A transient `info` |
| **repair** | Fix the design through an amendment: re-score, more items, a new instrument | `validity-failed`, `floor-ceiling`, `value-ties` |
| **sharpen** | Keep the question and design the next, sharper test that the failure points to, as a new experiment that depends on this one | `control-explains`, the first `flat-steps` |
| **narrow** | Shrink a claim's or thesis's scope to where the evidence holds, and record the cut | `no-transfer`, `shrinking-effect`, `thesis-refuted` |
| **pivot** | Same narrative, a different question or route to the same claim | the route is blocked but the claim is still wanted |
| **fork** | Start a new narrative from an anomaly or a pivot that no longer fits the parent's thesis | an unexpected strong result |
| **merge** | Combine duplicate experiments or narratives | `duplicate-work` |
| **park** | Stop for now without a verdict, and keep the state. It can be resumed | lack of budget, waiting on a decision elsewhere |
| **drop** | Stop with a reason and a verdict, write knowledge, and name the next sharper test | `kill-met`, the second `flat-steps`, an `exploration-expired` with nothing promising |

Every move is a record: the signal, the move, who made it, the policy level it ran under, and the reason. Moves appear on the timeline as `Pivot`, `Dropped`, `Decision` and so on.

## Guards

Self-correction can fail in three ways: giving up too early, going on too long, and never asking. The lab guards against each.

### Against giving up too early: the steelman guard

A failed test kills the tested *consequence*, not the hunch behind it. Before any drop on a line that came from a hunch, the director runs a steelman pass, the discipline of the `steelman-the-hunch` skill:

1. **Separate the hunch from the test.** Restate the hunch in the researcher's words. Name the mechanism, and name exactly which consequence this test checked.
2. **List what the failure rules out and what it doesn't.** Other consequences of the same mechanism? A floor effect? A weak manipulation?
3. **Name the next sharper test**, and file it as a hunch with this experiment as its parent.
4. **Watch for defection:** an easier, consensus-safe reading slipped into the design, and the test measured that reading instead of the hunch.

The experiment is dropped. The hunch survives in the inbox as a sharper test, unless the steelman finds nothing left. Even then, **retiring the hunch is always the researcher's call** (L0).

### Against going on too long: the sunk-cost guard

- **A narrative cannot exceed its budget** past the policy's tolerance without a decision.
- **`flat-steps` fires a second time on the same line** only once: the second firing is a drop, not another sharpening.
- **Effort without anything settling is capped.** `dead-end` needs no step to come back flat: a runner can write notes for hours on one approach and never finish a step. Past the `reroute` budget the heartbeat starts no runner on the experiment until it is rerouted, and the decider can't call it `moving` ([09-supervision.md](09-supervision.md#when-the-researcher-is-away-the-decider)).
- **The stall choice can't be "continue"** without a new budget and a named claim the next step will move.
- **The dashboard shows each narrative's cost per claim moved**, so a line that eats compute and moves nothing is visible at a glance.

### Against never asking: the decider's cap

The two guards above need a signal, and some dead ends never raise one. Each step passes, reviews go back and forth, and no claim gets closer; or it all works, and nobody would care. The decider judges every line for that, and the kit won't let a line be judged weak twice on new evidence and carry on ([09-supervision.md](09-supervision.md#when-the-researcher-is-away-the-decider)).

## The steering tick, step by step

Every hour, and at once on any `bad` signal, the director:

1. Reads the open signals, newest and most severe first.
2. For each, picks a move. If the move's policy level allows it, the director acts (L2 or L3). Otherwise it writes a decision (L1 or L0). Judged signals go to the critic before a drop.
3. Accounts for every active narrative: progressing, blocked or stalled. It forces the stall choice where it is due.
4. Triages the hunch inbox ([11-auto-hunches.md](11-auto-hunches.md)).
5. Reallocates budget and runners toward the narratives most likely to move a claim.
6. Writes its moves and decisions. The steward's next monitor tick builds the brief from them.

## Tuning

Detectors are only useful if they are trusted. Every dismissed signal records why. The weekly digest reports each detector's firings, its dismissals and its confirmed catches, so thresholds can be tuned from evidence instead of guesswork.
