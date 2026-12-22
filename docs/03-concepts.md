# Concepts

The words this lab uses, what each object is, and how the objects fit together. Every other document uses these terms in exactly these senses.

## The shape in one picture

```
Lab                      one folder · shared compute · shared search · one steward
 └─ Home "asr"           objective v3 · the bar · policy · page questions · templates
     ├─ Narrative N02    thesis: "..."                            state: converging
     │   ├─ Claim N02.C1   supported  ◀── E004.H1 holds · E009.H2 holds
     │   ├─ Claim N02.C2   testing    ◀── E011 running
     │   ├─ Claim N02.C3   open       ◀── hunch I041, adopted
     │   └─ paper/         outline · draft · figures
     ├─ Narrative N03    ...
     ├─ Exploration pool E013, E015         capped; each graduates or closes
     ├─ Hunch inbox      I038 I041 I044 ...  ranked, each with its provenance
     ├─ Knowledge        K01 ... K40          holds · fails · open · lesson
     ├─ Directives       the researcher's standing instructions, verbatim
     └─ Signals ─▶ Decisions                  what is off, and what only the researcher decides
```

## The objects

| Object | What it is | Written by |
|---|---|---|
| **Lab** | One installation: a folder holding one or more homes, the shared compute config and the steward's state. | the researcher (config) |
| **Home** | One research program: its own objective, bar, policy, page questions, templates and dashboard. A lab can hold many. | the researcher |
| **Objective** | What a home is trying to achieve, with a *mode* (answer, evolve, connect, explore, build), a deliverable and a horizon. Editable and versioned. | the researcher |
| **The bar** | Tests every experiment design in a home must pass before it is registered. | the researcher |
| **Policy** | What agents may do without asking, budgets, limits and decision timeouts. | the researcher |
| **Directive** | A standing instruction from the researcher, recorded verbatim with its time and scope ("small models only", "don't use the B200 this week"). | the researcher, or an agent quoting them |
| **Narrative** | A claim-shaped storyline the home is trying to establish or refute. It has a thesis, a ledger of claims, a kill criterion and a budget, and it ends in a paper or a null-result note. | director (writer of record); the researcher can edit |
| **Thesis** | The narrative's claim in one falsifiable sentence. Revisions are kept as history. | director |
| **Claim** | One statement the thesis needs, with its scope and the strength of evidence it requires. Its status is computed from evidence. | director (statement); steward (status) |
| **Ledger** | A narrative's table of claims: statement, evidence, status, what is still needed. | director and steward |
| **Hunch** | An idea that is not yet an experiment. It comes from the researcher or from the lab, and always carries its provenance. | anyone, through `lab hunch` |
| **Experiment** | One question, one design, built from a template, serving one or more claims. Pre-registered, run in baby steps. | its runner |
| **Template** | A kind of experiment: the questions its page adds, the design fields it requires, its ladder of steps, its validity checks and the detectors it turns on. | shipped; homes can add their own |
| **Page** | The human-facing view of an experiment or narrative: a short list of basic questions answered in plain words, with the detail one click below. The questions are set per home. | its runner or director |
| **Step** | One rung of an experiment's ladder (instrument check, smallest A/B, replication...), with a go rule written before it runs. | runner |
| **Hypothesis** | A falsifiable prediction with a number and a prior, registered before data. It names the claim it tests, or is marked exploratory. | runner |
| **Fact** | A named number with its source: file, field, script and version. Pages, briefs and papers cite facts and never retype numbers. | runner |
| **Evidence** | A judged hypothesis (or an exploratory result) linked to a claim, with its strength. | computed |
| **Knowledge** | What the lab has learned: *holds*, *fails*, *open*, *lesson*. One claim per entry, linked to experiments. | runners, director |
| **Connection** | A typed link between items in different narratives or homes (supports, contradicts, same mechanism, same confound, method transfer), with the action it implies. | director, steward |
| **Detector** | A rule over the records that produces signals: flawed design, dead end, drift, stale record, budget. | shipped; thresholds per home |
| **Signal** | One detector finding: what is off, the evidence, and the suggested move. | steward |
| **Judgement** | The decider's view of one line: progress, soundness and relevance, each with what shows it, and the move that follows. | decider |
| **Move** | The response to a signal: continue, repair, sharpen, narrow, pivot, fork, merge, park or drop. | director, within policy |
| **Decision** | A question only the researcher can answer, with options, a recommendation and a default that applies if no answer comes in time. | director; answered by the researcher |
| **Brief** | The short "since you last looked" summary: at most five items. | steward |
| **Agent** | A Claude session in a role: director, decider, runner, critic, scout, steward or writer. | — |

## Rules that hold everything together

1. **No orphans.** Every experiment serves a narrative or sits in the capped exploration pool. Every hypothesis names a claim or says it is exploratory.
2. **Every number is a fact.** A number on a page, in a brief or in a paper comes from a fact with a source. Prose that states a number no fact holds is flagged.
3. **Everything ends.** A narrative ends complete (paper) or dropped (null-result note). An exploration graduates into a narrative or closes. Each ending writes knowledge.
4. **Every hunch has a parent.** The researcher's own words, or the finding, connection, gap or failure that produced it.
5. **Statuses are computed where they can be.** Claim status follows from evidence and the strength bar. Narrative state follows from claim statuses. People and agents override with a written reason, never silently.
6. **One writer per file.** Each file has exactly one owner (see [08-agents.md](08-agents.md)). That is what lets twenty agents run at once.
7. **Text has budgets.** Every field a human reads has a word limit, enforced when it is written ([06-experiments.md](06-experiments.md#text-budgets)).

## Ids

| Object | Form | Example |
|---|---|---|
| Home | lowercase slug | `asr` |
| Narrative | `N` + 2 digits | `N02` |
| Claim | narrative + `.C` + number | `N02.C3` |
| Experiment | `E` + 3 digits | `E031` |
| Hypothesis | experiment + `.H` + number (amendments add a letter) | `E031.H1`, `E031.H1b` |
| Fact | experiment + `:` + name | `E031:effect_b_minus_a` |
| Hunch | `I` (for idea; `H` is taken) + 3 digits | `I041` |
| Knowledge | `K` + 2–3 digits | `K07` |
| Connection | `X` + 2 digits | `X05` |
| Signal | `S` + 3 digits | `S118` |
| Decision | `D` + 3 digits | `D014` |
| Directive | `R` + 2 digits | `R03` |

Across homes, prefix the home: `asr/E031`, `honesty/N02.C3`.

## From hunch to paper

```
              ┌──────────────────────── auto-hunches ◀──────────────────────────┐
              │                     (gaps · connections · dead ends · anomalies) │
              ▼                                                                  │
 the researcher ─▶ HUNCH ─triage─▶ EXPERIMENT ─register─▶ STEPS ─▶ FACTS ─▶ HYPOTHESES judged
                     │               (template,                                  │
                     │                claims it serves)                          ▼
                     └─seeds─▶ NARRATIVE ◀──────── claims move ◀──────────── EVIDENCE
                                   │
                    standing ──────┴────── dropped
                       ▼                      ▼
                 WRITER: paper          WRITER: null-result note
                       ▼                      ▼
            researcher approves         knowledge (fails, lessons)
                       ▼
             complete; knowledge (holds)
```

Detectors watch every arrow. A flawed design is sent back for repair; a dead end is dropped with its next sharper test named; a narrative that stalls is forced to a choice.

## Lifecycles at a glance

| Object | States | Detail |
|---|---|---|
| Hunch | inbox → adopted · parked · rejected · merged | [11-auto-hunches.md](11-auto-hunches.md) |
| Narrative | seed → active → converging → standing → complete; or dropped · paused · merged | [05-narratives.md](05-narratives.md) |
| Claim | open → testing → weak · supported · contested · refuted; or cut | [05-narratives.md](05-narratives.md) |
| Experiment | idea → designed → registered → running → done; or dropped · paused | [06-experiments.md](06-experiments.md) |
| Hypothesis | draft → registered → running → holds · partial · fails · inconclusive; or dropped · superseded | [06-experiments.md](06-experiments.md) |
| Signal | open → acted · dismissed · escalated | [10-monitoring-and-pivots.md](10-monitoring-and-pivots.md) |
| Decision | open → answered · defaulted · withdrawn | [09-supervision.md](09-supervision.md) |
