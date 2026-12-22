# Agents

In v1, every agent was a session the researcher opened by hand: one session per hunch, plus a tracker. That design makes the researcher the scheduler, so it cannot scale. In v2, agents have **roles**. The lab starts and stops them, and each role has its own files, its own loop and things it must never do.

## Roles

| Role | How many | Does | Writes | Never |
|---|---|---|---|---|
| **Director** | one per home | Plans the home's research. Triages hunches. Seeds, narrows, forks, merges and drops narratives within policy. Allocates budget. Starts and stops runners. Turns signals into moves. Writes decisions for the researcher | `narratives/*/narrative.json` and `NARRATIVE.md`, the hunch triage fields, `decisions.jsonl`, move records | Runs experiments. Approves anything above its policy level. Changes the objective, the bar or a directive |
| **Decider** | one per home, when needed | Stands in for a researcher who doesn't answer. Answers open decisions. Judges every line's progress, soundness and relevance, and ends or changes the ones that aren't worth it. Orders what waits on the researcher ([09-supervision.md](09-supervision.md#when-the-researcher-is-away-the-decider)) | `judgements.jsonl`, `decider.jsonl`, decision answers, and the moves its judgements call for | Touches the objective, the bar, directives, policy or spend caps. Approves papers or anything that leaves the lab. Retires a researcher's hunch |
| **Runner** | one per running experiment | Takes one experiment from design to done: fills in the template, answers the page questions, registers, runs the steps, records facts, judges hypotheses, writes knowledge | Its own experiment folder only, plus knowledge entries through `lab know` | Writes another experiment's files. Sets a claim's status. Scales up without approval |
| **Critic** | one per home, run on demand | Reviews designs before registration (the bar, the deciding control, the claim mapping, the cost). Reviews results before a verdict (do the facts support it?). Red-teams a converging narrative's thesis. Plays reviewer for a draft paper | `reviews/` (one file per review) | Edits what it reviews. Its findings go back as review items, which the author answers |
| **Scout** | one per lab, on demand | Literature: the novelty gate for a new narrative or experiment, related work for a paper, papers that bear on open claims. Proposes literature hunches | `literature/` entries; hunches through `lab hunch` | Treats a search as a test. A scout's finding is context, never evidence for a claim |
| **Steward** | one per lab | Reads everything: records, transcripts, job queues. Compiles state, computes claim statuses, runs the detectors, writes signals and the brief, serves and publishes the dashboard | `state/`, `signals.json`, `brief.json`, the compiled claim statuses | Edits any experiment, narrative or home file. Messages a runner except to relay a decision |
| **Writer** | one per converging narrative | Builds the paper from the ledger: the outline, the figure plan, the draft, the null-result note. Binds every number to a fact | `narratives/*/paper/` | Types a number by hand. Claims beyond the ledger's scope. Submits or publishes anything |
| **Researcher** | — | Writes the objective, the bar, the policy and directives. Brings hunches. Answers decisions. Approves papers and anything that leaves the lab | `HOME.md`, `home.json`, directives, and answers to decisions | — |

**Why separate roles?** Each separation closes a failure seen at the hackathon:

- **Runners don't grade their own claims.** The steward computes claim status, and the critic reviews results. An agent that designed a test is a poor judge of whether it passed.
- **The writer can't invent numbers.** It can only cite facts. That stops the summary drift the hackathon saw (two misses reported where the records showed four).
- **The director doesn't run experiments.** Planning and doing pull in different directions. A director that also runs experiments stops planning.
- **The director doesn't decide whether its own plan is worth it.** It steers from inside the plan, and a planner rarely finds its own line dull. The decider asks the outside question: knowing what we know, would we start this today?
- **The steward is read-only.** The tracker that verifies the records cannot also be a second writer of them. At the hackathon the tracker's file became the only real record, and a session edited it.

## Loops

| Loop | Agent | Cadence | What happens |
|---|---|---|---|
| Heartbeat | `lab run` (no model) | every 5 min | Apply due defaults. Compile and run the computed detectors. Poll compute, write finished jobs' GPU-hours and finished sessions' tokens to the spend ledger, release held jobs within caps and budgets. Start the agents below when they're due, within `max_live`, `live_runners` and the spend caps |
| Monitor | steward | when asked, or every 15 min without the heartbeat | The judgment the heartbeat can't do: transcripts against records, judged detectors. Without the heartbeat, also its mechanical tick |
| Steer | director | on the home's cadence (`cadence_minutes.steer`, hourly by default), and sooner when something new needs it: a bad or warn signal, a hunch in the inbox, an answered decision, a directive, a finished experiment | Act on open signals (choose a move within policy). Account for every narrative: progressing, blocked or stalled. Triage the inbox. Allocate budget. Write decisions |
| Decide | decider | as soon as a decision becomes its to answer; hourly while a line needs judging or a judged move isn't made; every 6 hours while the whole lab waits on the researcher. Not at all when nothing is due | Answer decisions, judge lines, make the moves, set the run order |
| Ideate | director with scout | every few hours, and whenever capacity is idle | Run the auto-hunch generators. Score, deduplicate and file new hunches ([11-auto-hunches.md](11-auto-hunches.md)) |
| Run | runner | a session whenever its experiment can move: not waiting on a job, a review or a decision | The experiment's next state. Log as it goes. End the session when it waits |
| Review | critic | a session whenever a review is its turn: just opened, or every blocking point answered | Write points, read the answers, close it. After two rounds of blocking points (`review.blocking_rounds`) it can only close it |
| Link | critic (or scout) | a session whenever the lab has proposed links waiting | Confirm or reject each proposed link between narratives ([11-auto-hunches.md](11-auto-hunches.md#where-connections-come-from)); a confirmed one becomes a hunch |
| Write | writer | on events: narrative converging or standing, a fact changed | Update the outline, figures and draft. Run the number check and the scope lint |
| Digest | steward | daily at a set hour, and on demand | A longer daily summary for the researcher: what each narrative gained, what was dropped and why |

Cadences are defaults; a home's policy sets its own. A hackathon home might steer every 30 minutes.

## How agents coordinate

- **Through records, not chat.** Agents learn about each other's work by reading records the owner wrote. A runner learns of a decision because the decision record names its experiment, and `lab brief` shows the decision on its next step.
- **Mailboxes for directed messages.** `homes/<home>/mail/<agent>.jsonl` is append-only, and only the lab's tools write to it. The director writes moves to a runner's mailbox ("stop after step 1", "add the shuffled-label arm"). A runner reads its mailbox at every step. When the recipient is a live Claude Code session, the director also sends the message directly, so a busy runner sees it sooner. Messages to `researcher` wait in the dashboard's Inbox until the researcher answers or marks them read (`lab mail researcher --done 2 "reply"`).
- **Leases** keep two agents out of one experiment or narrative ([06-experiments.md](06-experiments.md#leases-one-runner-per-experiment)).
- **Events.** Every write appends one line to the lab's event stream (`state/events.jsonl`). Loops that wait for something (a review waiting on a design, the writer waiting on a fact) watch this stream instead of polling files.

## Starting and stopping agents

- **The heartbeat starts them.** `lab run` (in a terminal that stays open) runs the loops above: it starts a home's director on its cadence or when something new needs it, a critic for each review that is the critic's turn, and a runner for each experiment that can move, including the first experiment of a seed narrative while there is room for it to become active. A runner whose sessions change nothing (`run.max_stalls`, 2 by default) isn't restarted until its experiment changes: a job ends, a review answers, the researcher edits it. Sessions that run past `run.max_session_minutes` (180) are stopped. One heartbeat runs per lab. `lab run --once --dry-run` shows what it would start, and `lab run --status` what it last did; the operations view shows the same. Its settings are in `lab.json` under `run`. When agents can't reach Claude (no network, a usage limit, an expired login), their sessions fail at once. Those don't count as stalls: each beat starts one agent to try, and the rest follow as soon as one works.
- **Quiet sessions are stopped.** A session quiet for `run.silent_minutes` (45) inside one reply, not inside a command it runs, is stopped: two agents once sat for hours in a single oversized reply. Its next session is told why, and to work in smaller steps.
- **Two hosts.** Each agent runs on Claude Code or Codex (`agents.host`, `agents.hosts`); critics run on the other model from the work by default. A host that can't be reached hands its agents to the other ([14-architecture.md](14-architecture.md#the-agent-host)).
- **A run's own budget.** A run lasts `run.hours` (2) with at most `run.agents` (3) live agents; 0 means no limit. Labs upgraded from before 2.5 keep 0 for both, so they run as they did. `lab run --hours 6 --agents 5 --pause-at 80 --weekly-pause-at 70` sets one run's length, its most live agents and its pauses over `lab.json`. When the time is up it stops its agents, which pick up from the records next time.
- **The heartbeat stays within the Claude plan's limits.** Each session reports how much of the 5-hour and weekly limits the account has used, the researcher's own sessions included. From 90% of the 5-hour limit (`run.usage_pause_at`) or 70% of the weekly one (`run.weekly_pause_at`), no Claude agent starts; Codex agents take the work when Codex is installed. At 97% (`run.usage_stop_at`), or as soon as a session runs on extra usage, the live agents are stopped; between beats it looks every 20 seconds. They start again by themselves after the reset, and the cut sessions don't count as stalls. `run.allow_extra_usage` lets the lab go on past the limits, which the plan can bill; only the researcher sets it. On its second day the lab ran 46 minutes on extra usage, because nothing read these reports.
- `lab spawn runner E031` starts a runner for E031 as a headless Claude Code session. Its role prompt and the experiment id are given, and its transcript is kept like any other session's. The director calls `lab spawn`; the researcher can too.
- `lab agents` lists live agents: role, target, state (busy, idle or ended), lease, last activity, and tokens and GPU-hours used today.
- `lab stop runner-E031` asks the runner to finish its current step and release its lease; `--now` stops it at once.
- **The researcher can always step in.** Open Claude Code or Codex in the project and say "continue E031", "be the director for `asr`" or "review N02's design", or run `lab as runner E031`. The session takes the role and its lease, which names the session, and works under the same rules as any agent. The heartbeat leaves that experiment alone while the lease holds.
- **Crashes.** When an agent dies, its lease expires and the steward raises a signal. The director restarts the agent. The new agent picks up from the records, because everything it needs is in files.

## Names

Agents are named by role and target, for example `director-asr`, `runner-E031`, `critic-asr`, `writer-N02`, `scout`, `steward`. Logs, the timeline and the dashboard use these names. No more `hackton-9e`.

## Budgets for agents as well as GPUs

Agents cost money and attention, as GPUs do. Every session's tokens (input, output, cache reads and writes), dollars and hours, and every job's GPU-hours, go to one ledger, `state/spend.jsonl`, attributed to the agent, its experiment, narrative and home, and the day. Live sessions count from their logs until they end. `lab spend` reports it (`--by day|narrative|exp|role|agent`), and the operations view shows today, the last seven days and each narrative.

The caps:

- **The lab:** tokens per day (`agents.tokens_per_day`, 20M by default) and dollars per day (`agents.usd_per_day`), and dollars per session (`agents.max_budget_usd`).
- **A home:** tokens and agent-hours per day (`budget.tokens_per_day`, `budget.agent_hours_per_day`), GPU-hours per week (`budget.gpu_hours_per_week`), GPUs at once, and live runners.
- **A narrative:** tokens, GPU-hours and agent-hours (`lab narr set N02 budget.tokens 5000000`). Raising an active narrative's budget is `budget.extend` (L1).

Over a daily cap, `lab spawn` and the heartbeat start no new agent and the brief says why; the researcher can start one anyway with `lab spawn ... --over-cap`. Over a GPU budget, held jobs stay held with the reason, until the budget is raised or the researcher runs `lab compute release --over-budget`. The director spends tokens and GPU-hours on the narratives most likely to move a claim.

### GPUs requested and running

`lab usage` and the Usage page also count GPUs on every cluster in `compute.clusters`. Requested is every GPU the account's jobs ask for, running or waiting in the queue; running is the part Slurm has handed out. Both cover the researcher's own jobs as well as the lab's, because a limit per user counts them together. A job counts for an experiment when it came through the lab's queue, or was run by hand under the lab's name for it (`<home>-E005-s0`). How hard a GPU works isn't measured.

Each heartbeat's status call fills this in (`state/gpus.json`, kept for 30 days). A cluster that doesn't answer keeps its last counts, marked as old, and a gap of more than 30 minutes between two looks isn't counted.

To watch a cluster without letting the lab submit there, set `"submit": false`:

```
lab config compute.clusters.b200 '{"host": "b200", "submit": false}'
```

What the lab itself may use is set with `lab compute limit <n>`, or "Change" on the Usage page: the most GPUs its jobs hold at once, over all clusters (`compute.max_gpus`, 0 by default). The researcher's own jobs don't count against it. A cluster's `cap` and a home's `budget.max_gpus_at_once` narrow it further. With `"submit": true` and a limit of 0, a cluster takes only jobs that need no GPU. How jobs are checked and run is in docs/14.

## File ownership

| Path | Owner |
|---|---|
| `lab/lab.json` | researcher |
| `homes/<h>/HOME.md`, `home.json` | researcher (the director may propose changes as decisions) |
| `homes/<h>/directives.jsonl` | researcher; an agent may append a directive only when quoting the researcher verbatim, with the source |
| `homes/<h>/narratives/N*/` (except `paper/`) | director |
| `homes/<h>/narratives/N*/paper/` | writer |
| `homes/<h>/experiments/E*/` | that experiment's runner (the lease holder) |
| `homes/<h>/experiments/E*/data/` | `lab data get` only, for that experiment's runner ([14-architecture.md](14-architecture.md#stored-files)) |
| `homes/<h>/hunches.jsonl` | append: anyone through `lab hunch`; triage fields: director |
| `homes/<h>/knowledge.json` | through `lab know` only (locked) |
| `homes/<h>/decisions.jsonl` | director creates; researcher answers; `lab` applies defaults |
| `homes/<h>/reviews/` | critic |
| `lab/literature/` | scout |
| `lab/state/`, `signals.json`, `brief.json` | steward |

The `lab` tool enforces ownership. It refuses a write from a role that doesn't own the path, and says who does.
