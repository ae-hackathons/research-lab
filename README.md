# research-lab

A research lab run by Claude and Codex agents together, from hunch to paper.

> **AE Math Hackathon entry, December 2026.** This lab produced two of the hackathon's results: a ~7p/4 lower bound for exact modular addition ([MAIS-O62](https://github.com/ae-hackathons/mais-o62-width)) and the exact binary constant for deterministic natural latents ([BIN-C2](https://github.com/ae-hackathons/natural-latents-binary-c2)). [site/index.html](site/index.html) shows what it does: a working simulation of its dead-end rule, real output and that lab's dashboards (for AE, the same page as a [Claude artifact](https://claude.ai/artifact/XSFrNgmEd8471qZGFXQm8n)).

You set the objective and bring hunches. Agents design, register, run and judge the experiments. Every experiment serves a **narrative**: a thesis with a few claims and a kill criterion. Each narrative is completed or dropped. A completed narrative becomes a paper whose numbers are all checked against the records. A dropped one leaves a short note on what was learned. You sit in the supervisor's chair: a brief of at most five lines, decisions with a recommended option, standing directives, and a dashboard that stays readable at hundreds of experiments.

Its design comes from a week of real use at a research hackathon: what held up, what broke and why ([docs/02](docs/02-lessons-from-the-hackathon.md)).

## What's in it

- **Homes.** A lab holds one or more homes. Each home has its own editable objective: answer a question, evolve an angle, find links between field A and field B, explore, or build. Each also has its own policy, page questions and narratives.
- **Narratives and claims.** Every hypothesis is tied to a claim of a narrative, or sits in the time-limited exploration pool. Claim statuses (supported, weak, refuted, contested and so on) are computed from the evidence against a strength bar. Nobody types them.
- **Templates for every experiment.** There are 16: A/B, ablation, dose-response, replication, generalization, scaling, instrument check, probe, loop, observational, qualitative, literature, analogy, theory, benchmark and pilot. Each has its own design fields, validity checks, step ladder and guide.
- **Self-correction.** Detectors watch for failed validity, floor and ceiling effects, a control that explains the effect, underpowered results, flat steps, shrinking effects, stalled narratives, duplicate work and more. Each raises a signal, and the director answers with a move: sharpen, narrow, pivot, drop or fork. A drop has to say what the steelman would try next.
- **Dead ends are measured, not judged.** The kit counts runner sessions and hours since anything about an experiment last settled (a step's outcome, a judged hypothesis, a verdict, a closed review). Hours are active time, so waiting on a job doesn't count. Past the home's budget (3 sessions or 4 hours; 2 and 2 in a hackathon) no runner starts on it until it is rerouted: sharpened, repaired or pivoted once, then parked or dropped, with the next approach filed as a hunch.
- **Two models, one lab.** Claude Code and Codex agents work side by side on the same records. A critic runs on the other model from the work it reviews, and each review says whether a second model checked it. When one model is down or near its limit, the other takes its agents.
- **Auto-hunches.** The lab files its own hunches from connections between experiments, dead ends and literature. Your own hunches are kept verbatim and ranked above the lab's.
- **Supervision.** The autonomy level is set per action:
  - L0: ask first.
  - L1: propose, with a default that applies at the due time.
  - L2: act and report.
  - L3: act and log.

  Directives are your standing instructions, enforced at registration. Completing a narrative and sending anything outside the lab always need you.
- **From narrative to paper.** The writer builds an outline and a draft from the claim ledger. Each number in the draft is a reference to a recorded fact. `lab paper check` catches bare numbers, broken references, overclaimed scope and silently dropped results before you approve.
- **Dashboard.** A local page (127.0.0.1, with a token) shows the lab, each home, narratives, experiments, the inbox, a map, knowledge, a timeline, operations, the paper and the archive. Every list has a cap. `lab publish` writes a read-only snapshot with your directives left out.

The design is in [docs/](docs/README.md), about 23,000 words. Start with [the vision](docs/01-vision.md) and [the concepts](docs/03-concepts.md).

## Choose a host

Every agent runs on a host: Claude Code (`claude -p`) or Codex (`codex exec`). Both use the same records, role guides, leases, review gates and dashboard. The kit needs Python 3.9 or newer and uses only the standard library.

| `agents.host` | Who the heartbeat starts | Select it |
|---|---|---|
| `claude` | Headless Claude Code sessions; critics on Codex when it is installed | Default, or `--host claude` |
| `codex` | Headless Codex sessions, sandboxed to the lab folder; critics on Claude | `--host codex` |
| `supervised` | No heartbeat: one Codex thread takes each role by hand | `--host supervised` |

`agents.hosts` picks a host per role: `claude`, `codex`, `other` (not the model that did the work under review) or `any` (the one with fewer live agents). New labs start with `{"critic": "other"}`, so every review is a second model's. While a host can't be reached (a usage limit, no network, an expired login), its agents start on the other one, and it is tried again every 30 minutes (`run.probe_minutes`). Near the Claude plan's limits, Codex takes Claude's work. `agents.max_live_by_host` caps each host, and `agents.codex: false` turns Codex off.

Your own chats join in too. In Claude Code or Codex, `python3 lab/lab.py as runner E031` prints the runner's brief, and `python3 lab/lab.py as runner E031 -- lease E031` runs one command in that role. An experiment's lease names the session that holds it, so a chat and a headless agent never work one experiment at once.

Each `lab run` has a budget: 2 hours and at most 3 live agents by default (`run.hours`, `run.agents` in `lab.json`; 0 means no limit). Flags change it for one run: `lab run --hours 6 --agents 5 --weekly-pause-at 60`. When its time is up it stops its agents and ends. The weekly limit has its own pause (`run.weekly_pause_at`, 70% by default), since your own work shares it.

### Codex

From this repository, optionally link the shared skills into `$CODEX_HOME/skills` (default `~/.codex/skills`) with `./install.sh --codex`. The commands below also work without installing skills. `init` copies the kit and role guides into your project. If `codex` isn't on your PATH but the VS Code extension is installed, `init` finds the CLI inside the extension (`agents.codex: "auto"`).

```sh
python3 skills/lab/kit/lab.py init /path/to/project --host codex --home-id asr --title "Speech recognition"
cd /path/to/project
python3 lab/lab.py objective set --goal "Measure transcription errors" --bar "Use held-out speech" --mode answer
python3 lab/lab.py hunch "Long pauses may cause repeated words"
python3 lab/lab.py run --once --dry-run
python3 lab/lab.py run              # 2 hours, at most 3 agents; --hours and --agents change that
```

Headless Codex agents run with `--sandbox workspace-write` in the lab folder: they read anywhere and write only there. Their role and name come in the environment, and every record still changes through `lab.py`. A Codex session that edits a record by hand raises a `hand-edit` signal. Codex reports tokens, not a share of its plan, so `lab usage` shows its tokens and the lab notices a usage limit when a session ends on one.

With `--host supervised`, nothing starts by itself: `run --once --dry-run` prints the queue, `as director asr` prints the director's brief, and `as director asr -- hunch list` runs a command as the director. This is how the December 2026 math labs ran.

To switch an existing project, stop its heartbeat first, refresh its pinned kit from the project root with `python3 /path/to/research-lab/skills/lab/kit/lab.py upgrade`, then `python3 lab/lab.py config agents.host claude` (or `codex`, or `supervised`).

### Claude Code

Install as a plugin from Claude Code

```
/plugin marketplace add <path or git URL of this folder>
/plugin install research-lab@research-lab
```

Or link the skills into `~/.claude/skills`, so that a `git pull` here updates them:

```
./install.sh
```

Headless agents require the `claude` CLI. `node` is optional and runs the dashboard's page test. ssh access to Slurm clusters is optional and puts jobs and GPU hours on the dashboard. A bucket of earlier runs is optional too: agents can read the folders you list, without the login ([docs/14](docs/14-architecture.md#stored-files)).

### Start with Claude Code

In your project, tell Claude Code your hunch, or "set up a lab". The `lab` skill runs:

```bash
python3 <skills>/lab/kit/lab.py init . --home-id asr --preset program --title "Speech recognition"
python3 lab/lab.py objective set --goal "..." --bar "..." --mode answer
python3 lab/lab.py hunch "your hunch, in your words"
python3 lab/lab.py run                     # the heartbeat: starts the director, runners and critics as needed
python3 lab/lab.py serve                   # the dashboard
python3 lab/lab.py brief                   # what needs you, five lines at most
```

## Presets

| Preset | For |
|---|---|
| `hackathon` | A sprint toward a submission |
| `program` | Continuous research toward papers (the default) |
| `evolve` | Pushing one angle as far as it goes |
| `link-hunt` | Finding links between two fields |
| `careful` | Work on real users or systems, where the lab asks before most actions |

`example/demo-project/` is a small made-up lab you can open first.

## The agents

| Skill | Role |
|---|---|
| `lab` | The entry point: setup, hunches, briefs, decisions, directives |
| `lab-director` | Steers one home: triages hunches, answers signals with moves, accounts for every narrative |
| `lab-decider` | Answers for you when you don't, and judges whether each line is progressing, sound and relevant. Ends or changes the ones that aren't |
| `lab-runner` | Runs one experiment from design to verdict, holding its lease |
| `lab-critic` | Reviews designs before registration, results before verdicts, theses and drafts |
| `lab-scout` | Checks novelty and related work, and files literature hunches |
| `lab-steward` | The monitor's judgment: transcripts against records, judged detectors, the digest, publishing (the heartbeat does the mechanical tick) |
| `lab-writer` | Writes outlines, drafts and null-result notes from the claim ledger |

### Headless Claude agents

These sessions run locally. Each runs under a role (`LAB_ROLE`), and the kit refuses any write a role doesn't own. By default an agent may run only the lab's own commands and read files. Experiments' code runs as jobs, on a Slurm cluster you allow. A runner writes the job, a critic reads it before it starts, and it runs in a sandbox with no network and no logins; its results come back to the experiment's folder. Agents never type a cluster command. You set how much they may use: `lab compute limit 4` (GPUs at once, 0 by default) and `submit` for each cluster in `lab/lab.json` ([docs/14](docs/14-architecture.md#compute)).

`lab run` is the heartbeat that starts them. Every 5 minutes it applies due defaults, compiles, polls and releases compute, and starts what the lab needs: each home's director on its steering cadence or when something new needs it (a signal, a hunch, an answered decision), its decider when a decision has gone unanswered or a line needs judging, a critic for each open review, and a runner for each experiment that can move. It stops restarting a runner whose sessions change nothing. Keep it in a terminal that stays open; `lab run --once --dry-run` shows what it would start. `lab spawn <role> <target>` starts one agent by hand.

The lab also proposes links between results in different narratives: the same mechanism, a contradiction, the same confound or the same failure (`lab links list`). A critic confirms or rejects each one, and each confirmed link becomes a hunch in the inbox.

`lab spend` reports what the lab used: tokens (input, output, cache reads and writes) and dollars from each agent session, agent-hours, and GPU-hours from each job, by day, narrative, experiment, role and agent. The caps:

| Cap | Where | Default |
|---|---|---|
| Tokens per day, lab-wide | `lab.json` `agents.tokens_per_day` | 20M (0: none) |
| Dollars per day, lab-wide | `lab.json` `agents.usd_per_day` | none |
| Dollars per session | `lab.json` `agents.max_budget_usd` | none |
| Tokens and agent-hours per day, per home | home `budget.tokens_per_day`, `budget.agent_hours_per_day` | none, 40 |
| GPU-hours per week, per home | home `budget.gpu_hours_per_week` | 400 |
| Tokens, GPU-hours and agent-hours per narrative | narrative `budget.tokens`, `budget.gpu_hours`, `budget.agent_hours` | none |

Over a daily cap, no new agent starts (live ones finish, unless `run.stop_over_cap` is set). Over a GPU budget, jobs that passed their check wait.

## Tests

```bash
cd tests && python3 -m unittest test_kit test_jobs test_data test_decider test_codex test_hosts  # end to end, including a 300-experiment lab
node tests/test_ui.js <compiled.json> <exp dir>  # the dashboard's views at scale
```
