# Auto-hunches

The lab proposes its own next ideas, from what it already knows: gaps in a narrative's claims, links between findings, contradictions, failures and surprises. That is how it keeps producing experiments and angles while the researcher is away.

At the hackathon the tracker wrote good ideas into `tangents.md`: 39 KB of them, ranked after the week, and none ever used. They failed for three reasons. They had no route into an experiment, no tie to a claim anyone needed, and no limit on how many could pile up. In v2, auto-hunches work through **narrative pull**. A hunch is worth something when it moves a claim the lab needs, or when it seeds a narrative there is room for.

## What a hunch is

```json
{"id": "I052", "home": "asr", "time": "2026-12-16T09:55Z",
 "text": "A neutral line that repeats the rule's key noun, but not its verb, should recover none of the effect if the effect runs through the verb.",
 "source": "dead-end", "parents": ["E031", "S118"], "by": "director-asr",
 "serves": {"narrative": "N02", "claims": ["N02.C2"]},
 "template": "ab", "est_cost": {"gpu_hours": 1.5, "agent_hours": 2},
 "score": {"value": 0.71, "p_move": 0.5, "weight": 1.0, "novelty": 0.9, "fit": 1.0},
 "state": "inbox"}
```

The researcher's own hunches have the same shape, with `"source": "researcher"` and their words kept verbatim in `text`.

**States:** `inbox` → `adopted` (it became an experiment or seeded a narrative), `parked` (good, but not now), `rejected` (with a reason) or `merged` (a duplicate of another hunch).

## Generators

Each generator reads one kind of record and writes hunches. The director runs them in the ideate loop, every few hours and whenever capacity is idle. A home weights them (`home.json`, under `hunches.weights`), and its mode sets the default weights ([04-homes-and-objectives.md](04-homes-and-objectives.md#modes)).

| Generator | Reads | Proposes | Example |
|---|---|---|---|
| **gap** | Claims that are `open` or `weak`, with their `still_needed` | The cheapest experiment that would move the claim | C4 is weak in 2 models: replicate in a third family |
| **dead-end** | Drops and their steelman pass | The next sharper test | E031's control explained half the effect: separate the rule's noun from its verb |
| **anomaly** | Exploratory results, and big misses of high-prior hypotheses | A registered follow-up of the surprise | A 0.8-prior hypothesis failed badly: test the opposite mechanism |
| **contradiction** | `contradiction` signals | An experiment whose result decides between the two claims | N02 says wording matters; N04 says only position does. Test both in one design |
| **connection** | Findings in two narratives, or two homes, that share a mechanism, a confound or a method | A test of the shared mechanism directly, or a transfer of the method | Three results point to cue words rather than observation: test paraphrases without those words |
| **generalization** | Claims supported in a narrow scope | A test at the next scope step: a family, a task, a size | Holds in Qwen: try Llama and Gemma |
| **lesson** | `lesson` knowledge entries and repeated `repair` moves | An `instrument` or `benchmark` experiment that fixes the method once for everyone | Three experiments hit judge disagreement: validate one judge |
| **literature** | The scout's finds that bear on open claims | A transfer, a replication, or the nearest test of a published claim | A 2026 paper reports the effect in 60 trials: replicate at scale |
| **cross-home** | Another home's facts and knowledge, matched to this home's objective | The same as `connection`, delivered to this home's inbox | The `honesty` home's probe result bears on the `asr` home's confidence calibration |

The hackathon's tracker ranked "cue words, not observation" first among its tangents, because three separate results pointed the same way. In v2 the **connection** generator would have filed that hunch the day the third result landed, against the claims it would move, and the director could have adopted it inside the week.

### Where connections come from

An agent can record a connection it notices (`lab connect E031.H2 E044.H1 --type same-mechanism --why "..."`). The lab also proposes them: `lab links discover` (run by the heartbeat every beat) compares the results of different narratives and proposes the strongest candidates.

- **What it compares.** Judged hypotheses, an experiment's findings and limits, failed validity checks, confound signals (`control-explains`, `floor-ceiling`, `value-ties`, `known-fail`), and drops with their reasons. Each pool experiment counts as its own narrative.
- **How it scores.** By the words two results share, weighted by how rare each word is in the home, so a shared topic word counts for little and a shared specific word for a lot. Model names, step labels and outcome words ("holds", "4 of 4") don't count.
- **What it proposes.** `same-mechanism` (both held), `contradicts` (one held, one failed), `same-confound` (both carry confound evidence), and `same-failure` (both failed). A result joined to several results of one other narrative becomes one link with them all, as `connect --also` records it.
- **Bounds.** At most 3 new proposals at a time and 6 waiting (the home's `links` settings: `max_new`, `max_open`, `min_score`, `min_shared`). A pair of experiments is proposed once: a rejected pair isn't proposed again, and a pair already linked isn't proposed at all.

A proposed connection is a guess from shared words, so it does nothing until someone judges it. The heartbeat starts a critic (`run.link_role`, or the scout) for the home when proposals wait. The critic reads both results and confirms (`lab connect X07 --confirm "why it holds"`, optionally with a sharper `--test` or a new `--type`) or rejects (`--reject "why not"`). Confirming files the link's hunch at once, so it reaches the director's inbox the same beat. `lab links list` shows what waits; the dashboard's inbox shows proposed links with Confirm and Reject. Proposed and rejected links never leave the lab in a published snapshot.

On the hackathon replay's final state (42 experiments, 255 results), the first proposals were: the audit and the "not a rule" line both raising the aligned choice after a misaligned record against a token-matched control, with opposite outcomes (N04 and N06); the spec pin raising the aligned choice under pressure in N04's experiments and in N07's replication; and N08's predictions about N03's held-out loops.

## Scoring

Each hunch gets a score the director uses to rank the inbox. The formula is deliberately simple, a guide for the director rather than a substitute for its judgment:

```
value = p_move × weight × novelty × fit ÷ cost
```

| Term | Meaning | Source |
|---|---|---|
| `p_move` | The chance the experiment moves a claim's status | The generator's estimate, checked by the director |
| `weight` | How much the claim matters: core claims count more; claims in converging narratives count more still | Ledger |
| `novelty` | 1 minus its overlap with existing hunches, experiments and `fails` entries | `lab find`, embeddings or keywords |
| `fit` | Fit with the current objective version and the directives; 0 if it breaks a directive | Objective, directives |
| `cost` | GPU-hours plus agent-hours, normalized for the home | Template defaults and the generator's estimate |

The director can always override the ranking, with a reason. The researcher's own hunches get a bonus (by default ×2), because the researcher's taste is the scarcest input the lab has.

## Triage

In each steering tick, the director takes the top of the inbox and decides:

| Choice | When | Policy level (program preset) |
|---|---|---|
| **adopt** into an experiment under an active narrative | It serves a claim, there is a runner slot, and it fits the narrative's budget | L2 |
| **seed** a narrative | It implies a thesis that no active narrative holds, and there is room under the narrative limit | L1 |
| **explore** in the pool | Promising, but not yet tied to any thesis, and the pool has room | L2 |
| **park** | Good, but no slot or budget now | L3 |
| **merge** | A duplicate of an existing hunch | L3 |
| **reject** | Breaks a directive, is out of scope, or duplicates a `fails` entry without a new angle | L3, and the reason is shown in the inbox |

## Limits

Generating ideas is cheap. Following them costs runner slots, compute and the researcher's attention. Limits keep the inbox useful:

- **Inbox size per home** (default 30). Past that, the lowest-scored hunches are parked automatically.
- **New auto-hunches per narrative per day** (default 5). This stops one prolific narrative from flooding the inbox.
- **Hunches shown in the brief:** at most 2, and only when one needs the researcher (a seed at L1) or is notable (it bridges two homes).
- **The exploration share** of the budget (15% under program, 30% under hackathon) caps the compute spent on hunches that serve no narrative yet.
- **Parked hunches expire** after 30 days unless something they depend on changes. Expired hunches are archived, not deleted, and `lab find` still searches them.

## What the researcher sees

The inbox view ([13-interface.md](13-interface.md)) shows the top hunches, one line each: the text, where it came from (with links to its parents), the claim it would move, its cost and its score. The researcher can adopt, reject, park or promote any hunch with one click, or say it in any session. Their choices are logged, and they train the director's sense of what the researcher values: the reasons the researcher gives for rejections are read back into the ideate loop.
