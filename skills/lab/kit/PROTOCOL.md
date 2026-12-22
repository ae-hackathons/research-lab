# Lab protocol (research-lab v2)

The rules every session in this lab follows, human or agent. The design behind them is in the research-lab repo's `docs/`. Read this once per session before writing records.

## The one rule

**Every write goes through `lab.py`.** It checks ownership, leases, limits and word budgets, writes atomically, and appends to `state/events.jsonl`. Never edit `*.json`, `*.jsonl`, `PAGE.md`, `KNOWLEDGE.md`, or the `<!-- lab:... -->` blocks by hand. Prose files (`README.md` outside its blocks, `NARRATIVE.md`, `HOME.md` outside its blocks, `paper/PAPER.md`) are written directly by their owner.

## The objects

| Object | Id | Where | Owner |
|---|---|---|---|
| Home | `asr` | `homes/asr/HOME.md`, `home.json` | researcher |
| Narrative | `N02` | `homes/<home>/narratives/N02-slug/narrative.json` | director |
| Claim | `N02.C3` | inside its narrative | director |
| Experiment | `E031` | `homes/<home>/experiments/E031-slug/card.json` | its runner (lease) |
| Hypothesis | `E031.H1` | inside its experiment | its runner |
| Fact | `E031:b_minus_a` | `facts.json` in its experiment | its runner |
| Hunch | `I052` | `hunches.jsonl` | anyone files; the director triages |
| Knowledge | `K07` | `knowledge.json` | runners and the director |
| Connection | `X05` | `connections.jsonl` | anyone records one; a computed one starts `proposed`, and the critic, scout or director confirms or rejects it |
| Signal | `S118` | computed by `lab compile` | the steward |
| Decision | `D014` | `decisions.jsonl` | asked by agents, answered by the researcher, or by the decider when they don't |
| Judgement | `J012` | `judgements.jsonl` | the decider |
| Directive | `R03` | `directives.jsonl` | the researcher's words |
| Review | `V007` | `reviews/V007.jsonl` | the critic |

Ids from another home carry its name: `asr/E031`.

## Every experiment

- serves a narrative (`--narrative N02`) or sits in the exploration pool (`--pool`, time-limited). There are no orphans.
- comes from a template (`lab template list`) and answers the home's page questions (`lab page E031`).
- has at most four hypotheses, each naming the claim it is evidence for (`--claim N02.C3`) or `exploratory`.
- is designed, reviewed by the critic, then **registered before any data**. Registered wording never changes; amendments are added with their time. Stored results (`lab data`) open only after registration; one opened earlier (`--peek`) is named in the log and in `PREREG.json`, and the design review weighs it.
- runs its ladder one baby step at a time; each step has a go rule.
- records every number as a fact with its source. Judged hypotheses name the facts they rest on.
- ends `done` with a verdict (GO, NO-GO, MIXED, INCONCLUSIVE) and a complete page, or `dropped` with why and the next sharper test.

A failed validity check means the design failed: the verdict can only be INCONCLUSIVE.

## Claims and narratives

Claim status is computed from the evidence, never typed: `open` → `testing` → `weak` or `supported`, or `refuted`, `contested`, `cut`. Evidence is strong when the hypothesis was registered before the data, meets the claim's seed and family counts, and the experiment's validity checks passed. A narrative is `seed` → `active` (at its first registration; it needs two claims and a kill) → `converging` (half its core claims supported) → `standing` (all supported, none contested, the red-team review passed) → `complete` (the researcher approved its paper), or `dropped` (a null-result note is written), `paused`, `merged`.

**Every narrative runs until it completes or is dropped.** A stalled narrative gets the stall choice: extend, narrow, pivot or drop.

## Autonomy

Each action has a level in the home's policy (`lab policy show`): **L0** ask (nothing happens without the researcher), **L1** propose with a default (applies at the due time), **L2** act and report in the brief, **L3** act and log. When a command needs a level you don't have, it writes the decision for you and says so. Completing a narrative and anything that leaves the lab are always L0. Changing the objective, the bar or a directive is the researcher's alone: an agent's `directive add` becomes an L0 decision quoting the words. A decision's options run `lab` commands; the kit refuses commands outside its list, `--force`, `--home` and `--out`, and a default never applies a researcher-only command.

When the researcher doesn't answer within the home's `decider.after_minutes`, the **decider** answers for them. It also judges every line's progress, soundness and relevance; a line judged weak twice in a row, on new evidence, ends or changes. What is the researcher's alone stays theirs.

## Word budgets

Titles 15 words, a narrative's title 8, one-liners 30, the design 80 words in 3 sentences, findings 40, limits 20, a hypothesis 40, a result or qualifier 8, a decision's title 12 and its why 40, a brief item 25. The command refuses longer text and says by how much. Detail belongs in `README.md` or the log.

## Who writes what

| Role | Writes | Never |
|---|---|---|
| researcher | objective, bar, policy, directives, answers, approvals | |
| director | narratives, claims, triage, moves, decisions | runs experiments |
| decider | answers for an absent researcher, judgements, the moves they call for | touches the objective, policy, spend caps or papers |
| runner | its experiment (holding the lease), knowledge | another experiment, claim statuses |
| critic | reviews, judgments of proposed links | edits what it reviews |
| scout | literature entries, literature experiments, hunches | treats a search as evidence |
| steward | compiled state, signals, the brief | records |
| writer | the narrative's `paper/` | types a number, submits |

The command line enforces this: a role that runs another role's command is refused.

## Reviews

A review goes back and forth: the critic's points, then the author's answers to every blocking one. It has two rounds of blocking points (`review.blocking_rounds` in the home); after that the critic closes it, pass or fail, and leaves what remains as notes. Notes never hold a review up.

## Leases

A runner takes its experiment's lease (`lab lease E031`) and every write renews it; it expires after an hour without writes. A director's writes don't take a lease. Another agent's write is refused while the lease is live. The researcher can write over a lease with `--force`, which is logged.

## Sessions and spend

The heartbeat (`lab run`) starts most agents: a director on its cadence or when something new needs it, a runner when its experiment can move, a critic when a review or a proposed link waits. Do your part and end the session: when you wait on a job, a review or a decision, stop, and a later session resumes from the records. A runner session that changes nothing counts as a stall, and after two the heartbeat stops restarting it until something changes. Effort counts too: past the home's `reroute` budget of sessions or hours with nothing settled (no step outcome, judged hypothesis or verdict), an experiment is a dead end and waits to be rerouted. Agents run on Claude Code or Codex; critics run on the other model from the work by default. A session quiet for 45 minutes inside one reply is stopped, so work in small steps.

Every session's tokens and every job's GPU-hours are counted (`lab spend`). Over a daily cap no new agent starts; over a GPU budget, jobs stay held. Raising a cap or a budget is the researcher's call, or a `budget.extend` decision.

## Time

Times are UTC, ISO 8601, to the second. `LAB_NOW` pins the clock for tests and replays.
