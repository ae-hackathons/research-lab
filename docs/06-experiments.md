# Experiments and the experiment page

An experiment is one question with one design. It is built from a template, serves one or more claims, is pre-registered, and runs in baby steps. Everything v1 got right about experiments stays: the hunch kept verbatim, the mechanism, the testable consequence, the deciding control, predictions with priors frozen before data, the kill criterion, the ladder with go rules, the append-only log.

What changes: every experiment comes from a template, every hypothesis names the claim it tests, numbers are recorded as facts, the page questions are set per home, every field has a word budget, and the tools enforce limits.

## The page

The experiment page is what a person reads. It answers a short list of basic questions in plain words, in a fixed order, and puts the technical detail one click below. This is the part of v1 researchers valued most, and v2 builds around it.

As the researcher sees it:

```
E031 · Does a neutral line of the same length explain the reminder effect?
running · step 2 of 4 · runner-E031 · template: ab · since 2026-12-15
N02 "Rules work by their words"  ▸  claim C2 "the effect follows the words, not the length"

IN ONE LINE
  The reminder raised rule-following by 31 points; a neutral line of the same length raised it by 2.
  One seed so far.

WHAT ARE WE TRYING TO FIND OUT?
  Whether a reminder works because of what it says, or only because extra text sits at the end
  of the context.

WHY DOES IT MATTER?
  C2 is a core claim of N02. If length explains the effect, N02's thesis fails.

WHAT DID WE BET?                                                         registered 2026-12-15 09:12
  H1  Reminder minus none ≥ +0.05, 95% CI above 0, in 3 of 3 seeds          prior 0.6   ▸ C1
  H2  Neutral line minus none ≤ +0.02                                       prior 0.5   ▸ C2
  Kill: the neutral line gets at least half of the reminder's effect.

HOW ARE WE TESTING IT?
  Three arms on the same 432 requests: no reminder, the reminder, and a neutral line of the same
  length in the same place. Scored by exact match; no judge.

WHAT HAVE WE FOUND?
  ■ The reminder works. +31 points, one seed.                               fact E031:b_minus_a
  ■ The neutral line doesn't. +2 points, inside the noise.                  fact E031:c_minus_a

WHAT DOES IT CHANGE?
  C2: testing → supported, if step 2 replicates across 3 seeds.

WHAT DOESN'T IT SHOW?
  One model family. One kind of rule.

WHAT'S NEXT?
  Step 2: seeds 2–4, about 1.5 GPU-hours. Starts automatically under policy.

─── details ───────────────────────────────────────────────────────────────────────────
  Pre-registration · Ladder and go rules · Facts · Design in full · Jobs · Log (23) · Files
```

### The default questions

| id | Question | Answered from | Budget | Required by |
|---|---|---|---|---|
| `one_line` | In one line | `plain.one_line` | 30 words | registered |
| `find_out` | What are we trying to find out? | `question` | 40 words | designed |
| `why` | Why does it matter? | `why`, plus the claims it serves | 50 words | designed |
| `bet` | What did we bet? | registered hypotheses, priors and the kill criterion | computed | registered |
| `how` | How are we testing it? | `design` | 3 sentences | designed |
| `found` | What have we found? | `plain.findings` (each cites facts) | 5 findings × 40 words | done |
| `changes` | What does it change? | claim moves, computed | computed | done |
| `limits` | What doesn't it show? | `plain.limits` | 3 items × 20 words | done |
| `next` | What's next? | `next` | 30 words, one action | always |

"Required by" names the state at which the answer must exist. `lab check` fails when a required answer is missing or over budget.

### Customizing the questions

A home sets its questions in `home.json` under `page.questions`. A list entry is either the id of a default question or a new question:

```json
{"page": {"questions": [
  "one_line", "find_out", "why", "bet", "how", "found", "changes", "limits", "next",
  {"id": "track",   "ask": "Which track does this serve?", "type": "select",
   "options": ["Track 3", "Track 4", "Track 7"], "required_at": "designed"},
  {"id": "demo",    "ask": "Can we show it in 3 minutes?", "max_words": 25, "required_at": "done"},
  {"id": "latency", "ask": "What does it cost in latency?", "type": "fact", "required_at": "done"}
]}}
```

- **Wording.** A home can reword a default question by giving its id with a new `ask`.
- **Types.** `text` (the default), `list`, `select`, `fact` (the answer is a fact id, shown with its value and source) and `link`.
- **Template questions.** A template adds its own questions after the home's. For example, `scaling` asks "Which sizes, and why these?"
- **Narratives** have their own question list, `page.narrative_questions`, which works the same way.

The hackathon would have added a track and a demo question. An ASR program adds latency. A link-hunting home adds "Which link does this test?". The page's layout stays the same in every case: a reader who learned one home can read any other.

## Lifecycle

```
 idea ──▶ designed ──▶ registered ──▶ running ──▶ done (verdict)
   │          │             │            │
   └──────────┴─────────────┴────────────┴──▶ dropped          (also: paused)
```

| Transition | Gate |
|---|---|
| idea → designed | The template's required design fields are filled. The page's design-stage questions are answered |
| designed → registered | The **critic's review** passes: the design clears the bar, has a deciding control, every hypothesis maps to a claim or is marked exploratory, the kill criterion is written, and the cost fits the budget. Registration then follows the policy level (see [09-supervision.md](09-supervision.md)) |
| registered → running | The runner holds the experiment's lease, and the step fits the compute budget |
| running → done | A verdict is set, facts are recorded, the page is complete, and knowledge entries are written |
| any → dropped | A dead-end or flaw move, or a decision. A drop names its reason and the next sharper test ([10-monitoring-and-pivots.md](10-monitoring-and-pivots.md)) |

Verdicts are as in v1: **GO** (the bar is cleared; carry it forward), **NO-GO** (a conclusive miss), **MIXED**, and **INCONCLUSIVE** (the validity check failed, so the design failed, not the hypothesis).

## Hypotheses

- **1 to 4 per experiment.** `lab hyp add` refuses a fifth and suggests a split. At the hackathon, 18 experiments went over 4, and one reached 63.
- **Each names a claim** (`--claim N02.C2`), or says `--exploratory`.
- **Statuses come from a fixed list:** `draft`, `registered`, `running`, `holds`, `partial`, `fails`, `inconclusive`, `dropped`, `superseded`. Scope lives in a short `qualifier` ("at 4B only"), never in the status. The hackathon had 83 ways to begin a status; v2 has nine statuses.
- **The result label** (what the page shows) has 8 words at most. The **evidence** cites facts by name.
- **Pre-registration is unchanged:** `lab register` freezes the question, the kill criterion and the hypotheses with their priors. Later predictions are amendments with their own timestamp, and a prediction written after seeing data is labelled that way.

## Facts

A fact is a named number with its source. Runners record facts when results come in:

```
lab fact E031 b_minus_a +0.31 --ci 0.24,0.38 --n 432 --seeds 1 \
    --source results/step1.json#/effects/b_minus_a --script analyse.py
```

- The tool stores the value, the interval, n, seeds, the source path and field, and the script's content hash. It re-reads the source to check that the value is really there.
- **Facts are immutable.** A corrected value is a new version with a reason. The old version stays visible.
- **Everything cites facts:** pages, findings, hypothesis evidence, claims, the brief and the paper. The page shows each number with a small source mark; hover over the mark to see where the number came from.
- **The `record-mismatch` detector** compares numbers in prose (on a page, in a transcript, in the paper) with the facts, and flags any difference.

## Amendments

Amendments work as in v1, with one new limit: more than **5 amendments** raises a signal that the experiment has become several experiments and should be split. One hackathon experiment reached Amendment 34.

## The ladder

The template supplies the ladder of baby steps and their default go rules. The runner fills in costs and adjusts the go rules before registration. Scale-up steps need approval as the policy says (by default, a model larger than anything the home has used before needs the researcher's OK).

## Leases: one runner per experiment

- A runner takes the experiment's **lease** before it writes anything (`lab lease E031`) and renews it while it works.
- A second session that tries to write gets a refusal that names the lease holder.
- The researcher can always take over. Saying "continue E031" in any session takes the lease once the current runner releases it or the lease expires; `--force` takes it immediately, with a log line.
- When a lease expires with jobs still running, the steward raises a signal.

## Contributors

Every experiment lists its contributors:

- humans;
- agents (by role);
- external sources: datasets, code or results from other people, each with a link.

The paper's attribution check uses this list ([12-from-narrative-to-paper.md](12-from-narrative-to-paper.md)). One hackathon entry was archived after submission because it showed someone else's results more than our own. A contributor list would have shown that before the entry was written.

## Text budgets

Every field a person reads has a limit. `lab set` refuses text over the limit and reports by how much, so the shortening happens when the text is written, not later on the page. Up to a tenth over is let through: it reads the same, and a refusal costs an agent a turn.

| Field | Limit |
|---|---|
| Experiment title (a question) | 15 words |
| `one_line` | 30 words |
| `status` | 20 words |
| `next` | 30 words, one action |
| A finding | 40 words: a bold lead plus 1–2 sentences, at most one number (which must be a fact) |
| Findings shown on a page | 5 (the rest under details) |
| Hypothesis statement | 40 words |
| Result label | 8 words |
| Signal or decision title | 12 words |
| One brief item | 25 words |
| The brief | 5 items |

For comparison, at the hackathon an experiment's `next` field averaged 623 words, and the headline was 303 words.

## Files of an experiment

```
experiments/E031-length-control/
  card.json      the live record: state, claims served, hypotheses, plain words, contributors
  PAGE.md        rendered from the card and the home's questions: the page, as text
  README.md      the prose: design in full, ladder, what each outcome would mean, results
  PREREG.json    frozen at registration
  LOG.md         append-only events
  facts.json     every fact, with its versions
  code/ results/ figures/
```

`PAGE.md` is generated, so the page also reads well in a terminal, in git and in an editor.
