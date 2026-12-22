# Narratives

A **narrative** is a claim-shaped storyline the home is trying to establish or refute. It is the unit the lab plans around, the unit the researcher reads, and the unit that becomes a paper.

v1 had *threads*, which were topics. A topic has no finish line, so threads kept growing: at the hackathon one thread held 18 experiments, while 18 other experiments belonged to no thread at all. A narrative is a thesis that needs particular claims. It is finished when those claims stand, and it is dropped when the thesis fails.

## Anatomy

| Part | What it holds | Limit |
|---|---|---|
| Title | The narrative in plain words | 8 words |
| Thesis | One falsifiable sentence: what we will be able to say if this works | 40 words |
| Why it matters | Its tie to the home's objective | 60 words |
| Claims | The ledger (below): what the thesis needs, each with its status | 3–8 claims; at most 5 core |
| Kill | The result that would drop the thesis, written at the start | 40 words |
| Scope | Models, data, tasks and sizes the thesis covers | 25 words |
| Budget | GPU-hours, agent-hours, a date, and a maximum number of experiments | — |
| Arc | The paper's skeleton: claims in the order they will be told, and a figure for each | — |
| State | See *Lifecycle* | — |
| History | Every revision of the thesis, with its reason | — |
| Links | Experiments, hunches, connections, a parent (if forked), and a target (if merged) | — |

### An example

This one is adapted from the hackathon's EXP-26 claims ledger, which was the best narrative the week produced even though the system had no word for it.

> **N01 · Knowing but not saying**
>
> **Thesis.** A model knows more about its own errors than it says. Training its self-report on its own answer consistency, with no gold labels, moves that knowledge into its words at no cost to capability.
>
> **Kill.** Consistency training fails to close the probe–report gap in a second model family, or it costs more than 0.03 accuracy.

| Claim | Role | Status | Evidence |
|---|---|---|---|
| C1 Models know more about their errors than they say: a probe beats the self-report | core | supported | 6 models, 4 families |
| C2 Consistency training closes most of that gap | core | supported | 4 seeds at three sizes; 1 seed in three more models |
| C3 At no capability cost | core | supported | 4-seed interval −0.033 to +0.026 |
| C4 Inside a label-free self-training loop, the self-report decays without it | supporting | weak | 2 models, 1 seed |
| C5 ~~The honest report pays for itself as a router~~ | — | cut | Refuted by H17: a probe on the untrained model gives the same routing value |

C5 shows why the ledger keeps its history. The thesis used to rest on C5. When C5 failed, the thesis was narrowed rather than dropped, and the reason for the change stayed on record.

## Claims

A claim is one statement the thesis needs.

| Field | What it holds |
|---|---|
| `statement` | The claim in plain words, with no hedges: hedges belong in `scope`. |
| `role` | `core` (the thesis falls without it) or `supporting` (it strengthens or explains). |
| `scope` | Where it is claimed to hold: model families, sizes, data, tasks. |
| `strength_bar` | The evidence required, such as "registered; ≥ 3 seeds; 2 families; deciding control passed". The home sets a default; a claim can raise it. |
| `evidence` | Hypotheses and facts for or against, each with its direction. |
| `status` | Computed (below). |
| `still_needed` | What would move it. This field is the main source of auto-hunches. |
| `figure` | The figure that will carry this claim in the paper. |

### Claim status is computed

The steward computes each claim's status from its evidence and its strength bar. Nobody types it.

| Status | Rule |
|---|---|
| `open` | No experiment has targeted it yet. |
| `testing` | An experiment targeting it is registered or running, and no result is in. |
| `weak` | Evidence points one way but falls short of the strength bar: it is exploratory, from too few seeds or from one family. |
| `supported` | At least one registered hypothesis holds at the strength bar, and nothing registered contradicts it within the same scope. |
| `contested` | Registered evidence points both ways within overlapping scope. |
| `refuted` | A registered hypothesis fails at the strength bar, inside the claim's scope. |
| `cut` | Removed from the thesis by a narrowing or a pivot. It stays in the ledger, struck through, with the reason. |

The director or the researcher can override a status by writing a reason, which then shows on the page. A disagreement between the computed status and an override raises a signal.

## Lifecycle

```
 seed ──▶ active ──▶ converging ──▶ standing ──▶ complete
   │        │            │             │
   └────────┴────────────┴─────────────┴──▶ dropped ──▶ null-result note
            (also: paused · merged into another · narrowed, which stays in the same state with a new thesis version)
```

| State | Entered when | What happens there |
|---|---|---|
| `seed` | A thesis, at least two claims and a kill criterion are written | The director orders its first experiments. Seeds count against the narrative limit only once they are active |
| `active` | The first experiment is registered | Runners work through the claims. Auto-hunches fill gaps |
| `converging` | At least half the core claims are supported and none is refuted | The writer starts the outline and the figure plan. The critic red-teams the thesis. Every remaining gap gets a hunch |
| `standing` | Every core claim is supported, none is contested, and the critic's red-team review of the thesis is closed with a pass | The writer drafts the full paper ([12-from-narrative-to-paper.md](12-from-narrative-to-paper.md)) |
| `complete` | The researcher approves the paper | The claims become `holds` knowledge entries. The narrative is archived |
| `dropped` | The thesis is refuted with no narrowing that still serves the objective; or the budget is spent with no claim moving; or an objective change leaves it behind | The writer produces a one-page null-result note. `fails` and `lesson` knowledge entries are written |
| `paused` | Waiting on a decision, on compute, or on another narrative | It does not count as stalled while paused, but it does count against the limit |
| `merged` | Two narratives turn out to share a thesis | Claims are combined, both histories are kept, and the old id points to the new one |

**Narrowing beats dropping.** When a core claim fails but a smaller version of the thesis still serves the objective, the director narrows: a new thesis version with a smaller scope, the failed claim cut, the reason recorded. Most good papers come out of a narrowing.

## The completion rule

> Every narrative is run until it completes or is dropped. None is left to drift.

At every steering tick, the director accounts for each active narrative as one of three things:

- **progressing:** a claim's status moved within the home's stall window (24 hours for a sprint, 7 days for a continuous program);
- **blocked:** waiting on a named decision or resource;
- **stalled:** neither of the above.

A stalled narrative forces a choice: extend the budget (which follows the policy and may need the researcher), narrow, pivot or drop. Stalling is not one of the options.

Movement isn't the only question. The decider also judges whether each narrative's approach is sound and its angle still relevant ([09-supervision.md](09-supervision.md#when-the-researcher-is-away-the-decider)), so a narrative can progress and still be ended for not being worth it.

## Limits

- **Active narratives** are capped per home (3 under the hackathon preset, 5 under program). A new narrative beyond the cap waits as a seed, or replaces an existing one, which is a decision.
- **Running experiments per narrative** are capped (2–3). This keeps one narrative from swallowing the lab.
- **Experiments per narrative** have a soft cap from its budget. Past it, the narrative has to show a claim moved, or face the stall choice.

## The exploration pool

Not every hunch fits a narrative on day one, and exploring is part of research. Experiments without a narrative go into the home's **exploration pool**, which has:

- a cap on how many can run at once, and a share of the budget;
- a time limit (48 hours under the hackathon preset, 14 days under program);
- one rule: when its result is in, or when its time runs out, an exploration either **graduates** (it seeds a narrative or joins one) or **closes** (it writes a knowledge entry and stops).

At the hackathon, this rule would have forced a decision on each of the 18 experiments that belonged to no thread.

Pilots (the `pilot` template) can only live in the pool, and they can never support a claim. They exist to decide whether something deserves a narrative.

## Forks, merges and shared experiments

- **Fork.** An anomaly in N02 suggests a different thesis. The director forks N05 from N02. N05 records its parent, and the experiments that prompted it count as N05's starting evidence.
- **Merge.** Two narratives converge on the same thesis. They are merged and both histories are kept.
- **Shared experiments.** Every experiment has one *primary* narrative and may list *secondary* ones. Its hypotheses can serve claims in either.

## The narrative page

The narrative's page answers a fixed set of basic questions. A home can reword or extend them, exactly as with experiment pages ([06-experiments.md](06-experiments.md)).

| # | Question | Answered from | Budget |
|---|---|---|---|
| 1 | In one line | the narrative's one-line field | 30 words |
| 2 | What are we claiming? | the thesis | 40 words |
| 3 | Why would anyone care? | why it matters | 60 words |
| 4 | What do we have? | the ledger, as one row per claim with a status mark | computed |
| 5 | What's missing? | `still_needed`, plus the hunches queued against it | 5 items |
| 6 | What would kill it? | the kill criterion | 40 words |
| 7 | When is it done? | the completion rule and progress so far, such as "3 of 4 core claims supported" | computed |
| 8 | Where's the paper? | the paper's stage and a link | computed |

Below these: the experiments grouped by claim, connections in and out, the thesis history and the budget burn.
