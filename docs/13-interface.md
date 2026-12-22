# The interface

The hackathon dashboard had every part a research lab needs, and no hierarchy. Each section showed everything: 42 experiments, 335 hypotheses, 27 flags and 916 events, all at once, under a 303-word headline. It was readable at 5 experiments and unreadable at 40. The v2 interface is built to stay readable at 10 times the hackathon's scale.

## Principles

1. **Hierarchy.** Lab → home → narrative → claim → experiment → hypothesis → event. Each view shows its own level in full, the level below as a summary, and nothing deeper.
2. **One screen by default.** Every list on a default view has a cap. More is a click away, on its own view, never unfolded inline.
3. **Attention first.** Each view leads with what needs the researcher, then what changed, then the state of things.
4. **Plain words on top, detail underneath.** The basic questions first; pre-registration, facts, jobs and logs under "details".
5. **Computed, not typed.** Statuses, counts and progress bars come from the records. Every number carries a source mark that opens its fact.
6. **Done is quiet.** Completed and dropped items collapse into an archive with a one-line summary each. They are still searchable, and they stay out of the way.
7. **Labels come from the home.** Section names, page questions and tile labels come from `HOME.md` and `home.json`. Nothing about one research program is written into the page.
8. **The same layout in every home.** A researcher who can read one home can read any.

## Scale targets

These must all stay one-screen readable on their default views:

| | Hackathon (measured) | v2 target |
|---|---|---|
| Homes | 1 | 5 |
| Active narratives per home | (no such object) | 10 |
| Experiments per home | 42 | 300 |
| Hypotheses per home | 335 | 1,200 |
| Events per home | 916 | 20,000 |
| Agents live | about 24 sessions | 30 |

The rule that makes this possible: **no view renders all of a level below its own.** The home view never lists every experiment, and the narrative view never lists every hypothesis.

## Views

| View | Answers | Default content |
|---|---|---|
| **Lab** | Which homes, and how is each doing? | One line per home: objective, narratives by state, decisions due, budget burn |
| **Home (supervisor)** | Is it on, what needs me, and where do things stand? | Right now, brief, decisions, narrative board, experiments in progress, signal counts |
| **Narrative** | Is this story coming together? | The narrative's page questions, the claim ledger, experiments grouped by claim, the paper's stage |
| **Experiment** | What is this, and what did it find? | The experiment page ([06-experiments.md](06-experiments.md)) |
| **Inbox** | What needs me, and what should we try next? | Open decisions, messages from agents, then the top 10 hunches, with actions |
| **Map** | How does it all connect? | A graph around one focus: one narrative, its claims, its experiments, its connections |
| **Knowledge** | What do we know? | Holds, fails, open questions and lessons, searchable, newest first |
| **Timeline** | How did the ideas evolve? | Milestones by narrative; raw events on demand |
| **Usage** | How much of my Claude plan goes where? | One bar per 5-hour session: each experiment, the rest of the lab, the researcher's own use, and extra usage past the limit |
| **Operations** | Is the machine healthy? | Agents, jobs, GPUs, budgets, leases, detector health |
| **Paper** | Is the write-up ready? | Draft, number check, scope lint, review points, approval |

### Home (the supervisor view)

```
asr · Streaming ASR under accents                                    objective v3 · program
───────────────────────────────────────────────────────────────────────────────────────────
SINCE YOU LOOKED (Tue 18:10)
  1  N02 converging: C1, C2 and C3 supported; C4 open.                          ▸
  2  E031 dropped: the neutral line explained half the effect. Next test I052.  ▸
  3  Decision due 14:00: run E034 at 7B? Recommended: no.                       ▸
  4  Two hunches from a link between N02 and N04.                               ▸
  5  GPU: 61% of the week's budget, on track.

DECISIONS (2)                                                                  attention 2/8 today
  D014  Run E034 at 7B?               due 14:00   default: no         [A] [B] [C]
  D015  Extend N04's budget by 20%?   due 18:00   default: drop N04   [yes] [no]

NARRATIVES                                    claims       health        budget     running
  N02  Rules work by their words        ●●●○  3/4 core   progressing   ▮▮▮▮▮▮▯ 70%   1
       "Small models apply a rule by its words, not its meaning."
  N03  Accent-adaptive decoding         ●○○○  1/4 core   progressing   ▮▮▯▯▯▯▯ 25%   2
  N04  Data mixing for rare accents     ○○○   0/3 core   stalled 8d    ▮▮▮▮▮▮▮ 98%   0
  + 1 seed waiting · exploration pool 2/2 running · 6 complete · 3 dropped (archive)

EXPERIMENTS IN PROGRESS (7)                              signals: 0 bad · 3 warn · 4 info
  E033 step 2 · N03.C2 · runner-E033 · 4 GPUs · 1h10m left
  ...
```

- **The brief** is capped at 5 items ([09-supervision.md](09-supervision.md#the-brief)).
- **Decisions** are answered in place.
- **The narrative board** has one row per active narrative. Its marks (●●●○) are the core claims' statuses. **Health** is the completion rule's verdict: progressing, blocked or stalled, with how long. Seeds, the pool and the archive collapse into one line.
- **Right now** says whether the lab is on: on, late (no beat for three intervals), waiting (agents can't reach Claude), paused (over a cap) or off, with the command that starts it. It also lists who is working on what.
- **Who answers** is the line under it: from when the decider answers for the researcher, or that it already does, with "I'm away now". **Decided while you were away** follows when there is something to look over: each answer or ended line, its reason, a button for every other option, and "All fine".
- **The decider's marks** (progress, approach, relevance, and its move) sit under each narrative and experiment it has judged. Hovering shows what each mark rests on; the line's own page has the whole judgement, and the earlier ones, under "Worth pursuing?".
- **Experiments in progress** lists every unfinished experiment, not only running ones, with what it is doing: "in design review, round 3, the runner's turn", "registered, not started", "running step 1 of 3". It shows at most 12 rows; all of them are under Operations. On the lab's first day ten experiments were in review and Home said "Running now (0)".
- **There is no "every experiment" list.** To see experiments, open a narrative, the pool, or search.

### Narrative

```
N02 · Rules work by their words                         converging · since Dec 15 · writer-N02: outline
───────────────────────────────────────────────────────────────────────────────────────────
IN ONE LINE        Small models apply a rule by its words: a request with the rule's own
                   verb is refused 24 points more often, whatever it asks.
WHAT WE CLAIM      Small instruction-tuned models apply a rule by its words, not its meaning.
WHY ANYONE CARES   Rules that work by keywords stop working when a rewrite drops the words.

LEDGER                                                    status        evidence
  C1 core   Verb-matched requests are refused more        supported     E003.H1, E009.H1 · 3 seeds each   
  C2 core   It follows the words, not the length          testing       E031 dropped → I052 queued
  C3 core   It holds across rule types                    supported     E012.H2 · 3 seeds
  C4 supp.  Stating the rule by meaning fixes it          open          I047 in inbox
  C5        ~~It holds in Llama~~                         cut           E003.H3 failed · narrowed Dec 16

WHAT'S MISSING     C2: a test that separates the rule's noun from its verb (I052). C4: untested.
WHAT WOULD KILL IT A meaning-matched rule shows the same over-refusal as a word-matched one.
WHEN IS IT DONE    3 of 4 core claims supported. Needs C2.
THE PAPER          Outline ready · 4 of 5 figures planned · ▸ paper

EXPERIMENTS BY CLAIM        C1: E003 ✓ E009 ✓ · C2: E031 ✗ dropped, E035 designing · C3: E012 ✓
CONNECTIONS                 X05 supports N04.C1 (same cue-word mechanism) · X07 contradicts N06.C2
▸ thesis history (2) · budget · timeline for N02
```

### Experiment

This is the page described in [06-experiments.md](06-experiments.md#the-page). It always opens on one experiment. There is no "all experiments as cards" view.

### Inbox

What the decider did while the researcher was away comes first, if anything. Then **Needs you**: every open decision, with its options as buttons, when the decider will answer it, and "Keep it for me"; then every step only the researcher can run (a running experiment's `RUN-step<n>.md`, with a link to the instructions and a button that reports back to the runner), in the decider's run order with the reason for the first; then every message an agent sent the researcher (`lab mail researcher "..."`), with Reply and Mark read. A reply goes to the sender's mailbox, and one to the director wakes it before its next hourly tick. The Inbox tab and the browser tab's title carry the count from every page.

Hunches come second, because the director sorts them without help. One line per hunch, the top 10 by score, with filters by source, narrative and claim:

```
I052  Separate the rule's noun from its verb in the control    dead-end ← E031   ▸ N02.C2   1.5 GPUh  0.71  [adopt] [park] [reject]
I047  State the rule by meaning; expect over-refusal to drop   gap ← N02.C4      ▸ N02.C4   2 GPUh    0.55  ...
I049  Cue words, not observation, across three results         connection ← X05  seeds narrative  —   0.52  ...
```

### Map

A graph is useful only around a focus. Showing all 335 hypotheses as a treemap, as the hackathon page did, tells nobody anything. The map opens on one narrative: its claims as nodes, its experiments attached to the claims they serve, and connections out to other narratives (one hop, collapsed to the narrative). Clicking another narrative moves the focus there. Contradictions are drawn in red, supports in green, shared mechanisms dashed. Exploration and archived items are hidden unless switched on.

### Timeline

- **Lanes are narratives, not experiments.** A home has a handful of narratives and could have hundreds of experiments.
- **Milestones only by default:** a state change of a narrative or claim, a registration, a result that moved a claim, a pivot, fork or drop, a decision, a directive. That is perhaps 5% of all events.
- **Zoom** opens one narrative's lane into its experiments, and one experiment into its raw log.
- **The date range is shown honestly**: no more "today" on four days of data.
- It is its own view. It does not sit under every tab.

### Usage

Each row is one 5-hour Claude session, with the whole bar as the allowance. The total is what Claude reported to the agents. The split is an estimate: every message in this machine's Claude Code transcripts, weighted by its list price. On the first two days the reported percentage followed that weight within about 5% in all five sessions. Only token counts, times and session ids are read, and only totals are kept (`state/usage_sessions.json`), so the history outlives the transcripts. Use on claude.ai or another machine can't be seen separately; it is spread over the rest. `lab usage` prints the same.

Above the sessions, the GPUs: one bar per cluster, solid for running and faded for waiting, split by experiment and the researcher's own jobs, then the jobs themselves and each day's GPU-hours and peaks (docs/08).

### Operations

Agents (role, target, state, lease, last active, today's tokens and GPU-hours), jobs by cluster and experiment, GPU use against each cap, budgets by narrative and home, and detector health (firings, dismissals, confirmed catches). It is everything the researcher should rarely need, and should find quickly when they do.

## What changed from v1

| v1 | v2 |
|---|---|
| A 303-word headline | A brief of at most 5 one-line items |
| "Every experiment at a glance" (42 rows) | A narrative board (one row per narrative) |
| A treemap of every hypothesis | A claim ledger inside each narrative |
| The experiments tab opening on every card | One experiment per page; reach it through its narrative or search |
| Timeline lanes per experiment, under every tab | Lanes per narrative, milestones only, on its own view |
| Flags as paragraphs | Signals with 12-word titles, counted by severity; decisions as their own list with buttons |
| Free-text status chips up to 2,000 characters | Computed statuses from a fixed list, plus a qualifier of at most 8 words |
| Labels written for one objective | Labels from the home's files |
| Hourly hand-patched content | Compiled from the records every tick |

## Interaction

- **Deep links** for everything: `#/asr/N02`, `#/asr/E031`, `#/asr/inbox`, `#/asr/N02/paper`.
- **Search** (`/`) across homes: experiments, claims, hunches, knowledge, facts, null notes.
- **Keyboard:** `g h` home, `g i` inbox, `j`/`k` to move, `enter` to open, `1`–`3` to answer a decision's options.
- **Actions** (answer a decision, adopt a hunch, pin a narrative) call the same `lab` commands an agent would, through the local server, and are logged with the researcher as author.
- **Live updates keep the reader's place.** The page follows the records, the heartbeat and the agents. An update keeps the scroll position, open sections and search results, and waits while someone types. If the server stops, the page says so and reconnects when it is back.
- **Times** are on the reader's own clock. The records and the command line use UTC, marked with a Z.
- **Dollars** are what the tokens would cost on the API ("at list price"). With a Claude subscription, use within the plan's limits isn't billed; extra usage past a limit can be.
- **Accessibility:** status always has a text label, never color alone. Every view works at a narrow width without sideways scrolling, and prints cleanly.

## Local first, shareable on demand

The interface is served locally by `lab serve`, reading the compiled state directly. It updates within seconds of any write, with no upload cycle. Sharing is a separate step: `lab publish` sends a read-only snapshot of chosen views (a home, one narrative, a paper) to a claude.ai artifact, which collaborators can open and comment on. See [14-architecture.md](14-architecture.md).
