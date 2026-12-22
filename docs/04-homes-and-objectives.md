# Homes and objectives

A **home** is one research program. A lab can hold several, and each home has its own:

- objective;
- bar;
- policy;
- page questions;
- templates;
- dashboard;
- narratives, experiments, hunches and knowledge.

Homes share three things: the lab's compute, the researcher, and search. A session in one home can find what another home knows, and the director looks for links across homes.

Some homes one researcher might keep at once:

| Home | Objective (abridged) | Mode | Horizon | Deliverable |
|---|---|---|---|---|
| `asr` | Make streaming speech recognition hold up on accented speech without going over 200 ms of latency | answer | continuous | paper |
| `honesty` | Push the honesty-dividend result as far as it goes: more families, sizes and tasks, until it breaks | evolve | project | paper |
| `psych-x-llm` | Find which findings in moral psychology predict how language models behave under self-training | connect | project | report, then paper |
| `hackathon-2026` | Alignment that survives self-improvement: three entries by Saturday 15:00 UTC | explore | sprint | submissions |

## The objective

The objective is the one thing the researcher must write. Everything else has a default.

| Field | What it holds |
|---|---|
| `statement` | One paragraph in the researcher's words: what this home is trying to find out or build. |
| `mode` | The shape of the question: `answer`, `evolve`, `connect`, `explore` or `build` (see below). |
| `horizon` | `sprint` (a deadline), `project` (milestones) or `continuous` (a cadence, such as a monthly report). |
| `deliverable` | What an ending produces: `paper`, `submission`, `report`, `memo` or `artifact` (a benchmark, a tool). |
| `success` | What "done" means for the home: "one standing narrative with a paper", "three submissions by December 12, 15:00 UTC", "a monthly report". |
| `out_of_scope` | What not to pursue, even when it is interesting. |
| `version`, `history` | Each edit is a new version, with its time and reason. |

### Modes

The mode tells the lab what kind of narrative to build, which hunches to favor and when the home is done.

| Mode | The question | A narrative's thesis looks like | Done when | Hunch sources favored | Templates favored |
|---|---|---|---|---|---|
| `answer` | Does X do Y? | The answer, stated with its scope | A narrative stands, whether the answer is yes or no | gaps, dead ends | `ab`, `replication`, `generalization` |
| `evolve` | How far does this result go? | The strongest version of the result that is still true | Claims widen in scope until the result reaches a limit and the limit is mapped | generalization, anomalies | `generalization`, `scaling`, `ablation` |
| `connect` | What links A and B? | "Mechanism M from A predicts P in B" | A link predicts something new and survives a test | connections, literature, cross-home | `literature`, `analogy`, `ab` |
| `explore` | What here is worth pursuing? | Many short seeds; few survive | N narratives stand or are dropped by the deadline | all sources, larger exploration share | `pilot`, `literature`, `ab` |
| `build` | Can we make a thing that meets spec S? | "Method M meets S on held-out data" | The spec is met and documented | dead ends, lessons | `benchmark`, `instrument`, `ablation` |

## The bar

The bar is a list of tests every design must pass before it is registered. It works exactly as in v1. Write it as tests a design can pass or fail, not as values. The critic checks every design against the bar at registration ([08-agents.md](08-agents.md)).

The hackathon's bar is a good example: *positive pressure* (the loop's own optimization pushes toward the property) and *survives self-improvement* (there is a reason it holds as model t trains model t+1).

## Changing the objective

Objectives change; the hackathon's changed on its second day. In v2 a change is an event with consequences:

1. The researcher edits `HOME.md`. The lab records a new objective version, with its time and reason.
2. The director re-scores every open narrative and every hunch in the inbox against the new version. It proposes keep, narrow or drop for each one.
3. The proposals arrive as one batch decision, with defaults. Most researchers accept the batch and fix the one or two it got wrong.
4. Every narrative, experiment and hunch records the objective version it was born under. A detector flags work that still serves an old version ([10-monitoring-and-pivots.md](10-monitoring-and-pivots.md)).

## Presets

A preset bundles a mode, a horizon, a policy, limits, page questions and a deliverable. A new home starts from a preset and changes what it needs to.

| Preset | Mode | Autonomy | Active narratives | Decision timeout | Exploration share | Page questions it adds |
|---|---|---|---|---|---|---|
| `hackathon` | explore | high | 3 | 1 h | 30% | "Which track?", "Would a judge call it new?", "Can we show it in 3 minutes?" |
| `program` | answer | medium | 5 | 12 h | 15% | none |
| `evolve` | evolve | medium | 2 | 12 h | 10% | "How far does it go so far?", "Where did it break?" |
| `link-hunt` | connect | medium | 4 | 24 h | 25% | "Which link does this test?", "What does it predict that neither field predicts alone?" |
| `careful` | any | low: every registration and every drop needs an OK | 3 | none: waits | 10% | none |

Autonomy levels and the exact actions behind "high", "medium" and "low" are in [09-supervision.md](09-supervision.md).

## Customizing a home

Two files define a home. The researcher writes the first; either the researcher or the director (by proposal) edits the second.

**`HOME.md`** is prose, owned by the researcher:

```markdown
# Streaming ASR under accents

**Owner:** <name> · **Preset:** program · **Objective version:** 3 (2026-12-20)

## Objective
Make streaming ASR hold up on accented English without going over 200 ms of added latency.
Success: one narrative standing with a paper, showing a method that cuts WER by at least
15% relative on the accented test sets at matched latency.

## Out of scope
Non-streaming models. Proprietary data. Anything that needs more than 8 GPUs at once.

## The bar
1. Measured on at least two accented test sets, one of them held out until registration.
2. Latency reported at p50 and p95, measured the same way for every arm.
3. A deciding control: the same compute or data budget spent without the method.

## Directives
- R01 (2026-12-15) "Whisper-small and smaller only until I say so."
- R02 (2026-12-18) "Don't touch the L2-ARCTIC speakers we use for the final eval."

## Glossary
- **WER:** word error rate. **RTF:** real-time factor.
```

**`home.json`** holds the settings the tools read:

```json
{
  "id": "asr",
  "preset": "program",
  "objective": {"mode": "answer", "horizon": "continuous", "deliverable": "paper", "version": 3},
  "limits": {"active_narratives": 5, "running_per_narrative": 2, "hypotheses_per_experiment": 4,
             "exploration": {"max_running": 2, "budget_share": 0.15, "ttl_days": 14}},
  "budget": {"gpu_hours_per_week": 400, "max_gpus_at_once": 8, "agent_hours_per_day": 40, "tokens_per_day": 0},
  "policy": "see 09-supervision.md",
  "page": {"questions": ["one_line", "find_out", "why", "bet", "how", "found", "changes", "limits", "next",
                         {"id": "latency", "ask": "What does it cost in latency?", "max_words": 25,
                          "required_at": "done"}]},
  "templates": ["ab", "ablation", "dose", "replication", "generalization", "benchmark", "instrument", "pilot"],
  "detectors": {"flat_steps": {"n": 2}, "underpowered": {"min_seeds_for_claim": 3}},
  "hunches": {"weights": {"gap": 3, "dead_end": 2, "connection": 1, "literature": 1, "anomaly": 2}}
}
```

Everything a page shows, including tile labels, section names and question wording, comes from these two files. Nothing about one research program is hard-coded into the page.

## Several homes at once

- **Directors.** Each home has its own director. One steward serves the whole lab.
- **Compute.** Every home has its own budget, and the lab has an overall cap. When homes compete for GPUs, the lab's policy decides who goes first (priority, or fair share).
- **Search.** `lab find` searches every home by default, and the results say which home each hit comes from.
- **Links across homes.** A connection between two homes is proposed to both directors. A hunch that one home produces for another lands in the other home's inbox, with its provenance.
- **The supervisor view** lists every home, one line each. You can pin one home as your default.
