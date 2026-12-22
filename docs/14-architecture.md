# Architecture

How v2 is built. This is written for whoever implements it, human or agent. It keeps what made v1 robust (plain files, one writer per file, a standard-library CLI, skills as the agents' instructions) and changes what failed at scale.

## Constraints

- **Plain files.** Records are JSON (machine fields), Markdown (prose) and JSON Lines (append-only streams). There is no database to run. Everything can be read with `cat` and diffed with `git`.
- **Python standard library only**, Python 3.9 or later, as in v1. The `lab` tool must run on any machine where a research session runs.
- **One root.** A lab lives in one folder, and every path in its records is relative to that folder. Moving the folder breaks nothing. No more move log and undo script.
- **Git is the history.** The lab is a git repository. Draft versions, record changes and paper revisions are commits, not `v35` in a file name.
- **The CLI is the only writer.** Agents and the interface write through `lab` commands, which validate, enforce ownership and budgets, and append to the event stream. The interface never writes files directly.
- **It works offline.** Everything except publishing, literature search and remote compute works with no network.

## Layout

```
lab/
  lab.json                      homes, compute, agent host, publishing
  PROTOCOL.md                   the rules, generated from this design for agents to read
  templates/<name>/             template.json, GUIDE.md
  literature/                   the scout's entries (one JSON file each)
  homes/<home>/
    HOME.md                     objective, bar, out of scope, directives (prose), glossary
    home.json                   mode, horizon, deliverable, policy, limits, budgets, page questions
    directives.jsonl            standing instructions, verbatim
    decisions.jsonl             decisions and their answers
    hunches.jsonl               hunches (append), triage fields set by the director
    knowledge.json              K-entries; KNOWLEDGE.md is generated from it
    narratives/N02-rules-by-words/
      narrative.json            thesis, claims, kill, scope, budget, arc, state, history
      NARRATIVE.md              prose: why, the thinking behind the thesis
      PAGE.md                   generated from the home's narrative questions
      paper/                    OUTLINE.md, PAPER.md or NULL.md, figures/, build/
    experiments/E031-length-control/
      card.json  PAGE.md  README.md  PREREG.json  LOG.md  facts.json
      code/  results/  figures/
      data/                     stored files it opened (not in git) and opened.jsonl, the record of them (in git)
    connections.jsonl           typed links between results, claims and narratives
    moves.jsonl                 the director's moves; signal_actions.jsonl, judged_signals.jsonl
    judgements.jsonl            the decider's judgements; decider.jsonl: away marks, acknowledgements, the run order
    reviews/                    the critic's reviews, one file each
    mail/<agent>.jsonl          directed messages to agents
    leases/                     who is writing what, now (not in git)
    templates/<name>/           this home's template overrides
  state/
    events.jsonl                every write, one line each, append-only (in git)
    <home>/claims.json          each claim's status history (in git)
    <home>/signals_registry.json  stable signal ids, which signal actions refer to (in git)
    <home>/compiled.json        compiled state of one home: what the interface reads (rebuilt)
    <home>/exp/<E031>.json  signals.json  search.json   (rebuilt)
    agents.json  jobs.json  serve.json  publish/      (local to the machine)
    data/<store>.tsv.gz         the names and sizes in each bucket's allowed folders (local, listed again when old)
  kit/                          the pinned kit: labkit/, templates/, ui/ (`lab upgrade` refreshes it)
```

The lab's `.gitignore` keeps history in git and leaves out what `lab compile` rebuilds and what is local to one machine.

Large outputs (checkpoints, generations, big result sets) do not belong in the lab folder. `lab.json` names a store (a path or a bucket). Records refer to large files by store path and content hash, and `lab doctor` checks that every reference resolves.

## The `lab` command

One command replaces v1's `lab.py` and `track.py`. Its groups:

| Group | Commands |
|---|---|
| Setup | `init`, `home new --preset`, `migrate`, `check`, `doctor`, `template list/show/new` |
| Reading | `brief`, `status`, `show <id>`, `page <id>`, `find <words>` |
| Hunches | `hunch "<text>"`, `hunch adopt/park/reject/merge <id>`, `ideate`, `links discover/list`, `connect` (`--confirm`, `--reject`) |
| Narratives | `narr new`, `narr set`, `claim add/set/cut`, `narr state <id> <state>` |
| Experiments | `new --template --narrative`, `set`, `plain`, `hyp add/set`, `register`, `amend`, `log`, `fact`, `lease`, `verdict`, `drop`, `revive` |
| Knowledge | `know add/set/list` |
| Supervision | `decide <id> <option> "<why>"`, `decisions` (`--keep`, `--withdraw`), `decider` (`away`, `ok`, `on`, `off`, `order`), `judge <id>`, `directive add/revoke`, `policy show` |
| Agents | `run` (the heartbeat), `spawn <role> <target>`, `agents`, `stop <agent>`, `mail <agent>`, `spend`, `config <key> <value>` |
| Steward | `compile`, `detect`, `serve`, `publish` |
| Compute | `compute submit/status/log/show/cancel/places/release`; the researcher's `compute limit <n>` and `compute local on/off` |
| Stored files | `data`, `data find <words>`, `data ls <folder>`, `data get <file> --exp E031` |
| Paper | `paper outline/build/check/lint/export <narrative>` |

Every write command:

1. finds the caller's role, from the `LAB_ROLE` and `LAB_AGENT` environment variables that `lab spawn` sets, or `researcher` in a session the researcher opened;
2. checks ownership and leases ([08-agents.md](08-agents.md#file-ownership)), limits and word budgets;
3. writes atomically (a temporary file, then a rename), under a lock for shared files;
4. appends one line to `state/events.jsonl`;
5. prints what changed, and any signal the write raised at once (such as a fifth hypothesis being refused).

v1's `lab.py` commands remain as aliases for one release, so v1 sessions keep working during the migration.

**Roles are enforced.** Each command checks the caller's role (`LAB_ROLE`) before it writes: a runner writes only its own experiment, a critic only reviews, the decider only what an absent researcher left it, the steward only compiled state and signals, the writer only its narrative's paper. The researcher can do anything. `lab connect` takes three or more results (`--also`, or `connect X05 --add E033:fact`) when several point the same way.

**The kit is pinned.** `lab init` copies the kit into `lab/kit`, so a lab keeps working while the kit changes. `python3 <newer kit>/lab.py upgrade` refreshes it; a heartbeat or dashboard that is already running keeps the old kit until it is restarted, and `upgrade` says so.

## Compiling and detecting

- `lab compile` reads every record and writes `state/<home>/compiled.json`, the single document the interface reads, plus one detail file per experiment. It rebuilds from the records every time: at 300 experiments that takes about 0.2 seconds, so v2 ships without an incremental compiler. One can be added if a lab outgrows the full rebuild; it must give the same result.
- **Claim statuses and narrative progress** are computed during compile, using the rules in [05-narratives.md](05-narratives.md).
- **Computed detectors** are Python functions registered by name, each with its default thresholds. `lab detect` runs them over the compiled state and writes signals. They are deterministic and testable.
- **Judged detectors** (such as `scope-drift` on prose, or `duplicate-work` by meaning) need a model. The steward agent runs them during its tick and writes their signals through `lab`, marked `judged` with a confidence. The CLI itself never calls a model.

## The interface

- `lab serve` starts a small local web server (the standard library's `http.server`), bound to `127.0.0.1` with a token in its link. The token is kept across restarts, so an open page and its link keep working; `lab serve --new-token` replaces it.
- The server serves `ui/` and three JSON endpoints: the compiled state, a stream of updates (server-sent events following `events.jsonl`), and actions. Each action maps one-to-one onto a `lab` command run as the researcher.
- The page is static HTML and JavaScript with no build step. Each view's sections and labels come from the compiled state (which includes the home's question lists and labels), so no research program is ever written into the page.
- A headless page test (as in v1's `test_page.js`) renders every view from fixture states, including the hackathon replay, and fails on errors, on lists over their caps, and on fields over their word budgets.

## Publishing and sharing

The local interface is for working. Sharing is separate:

- `lab publish <view> [--home h] [--narrative N02]` writes a read-only snapshot of the chosen views: the compiled state, trimmed to those views, plus the static page.
- The steward session uploads the snapshot to a claude.ai artifact through the artifacts connector, and keeps the slug in `lab.json`. Each publish replaces the snapshot, so the artifact never accumulates thousands of uploads the way the hackathon's did.
- **Snapshots exclude** transcripts, mailboxes, decisions' free-text answers and what their options would run, agents' details, paths on the researcher's machine, and anything under `directives.jsonl` (including directive text in signals), unless a home's publish settings include directives explicitly. A snapshot keeps only the state fields the views read. A narrative or paper snapshot keeps only that narrative's experiments, timeline, knowledge and connections. Every `<` in the embedded data is escaped.
- **The server** checks the Host header and the link's token on every API call, compares the token in constant time, serves agent-written SVG files under a sandboxing Content-Security-Policy, and runs one action at a time. The token is in `state/serve.json` (mode 600, out of git), which any process running as the same user can read: a local agent with shell access beyond the lab's own commands could use it. That is why agents' tools are restricted by default.
- **Agents' file tools can't touch records.** `lab spawn` denies Edit and Write on the lab's `.json` and `.jsonl` files, its kit and its launcher, so records change only through `lab` commands and their checks. Agents still write prose (README.md, code) directly. Checked in a live run: an agent told to edit `home.json` was refused.
- Collaborators comment on the artifact. The steward reads the comments into the inbox (as hunches) or the critic's queue (as review points), with the commenter's name.

## The agent host

Every agent runs on a host, behind the same `spawn`, `stop` and `agents` functions (`ops.py`), and `hosts.py` says which. `agents.host` is the heartbeat's default: `claude`, `codex` or `supervised`. `agents.hosts` overrides it per role with `claude`, `codex`, `other` or `any`. Labs from before 2.5 said `local` for Claude and `codex` for supervised Codex; `upgrade` renames both.

### Headless Claude Code (`claude`)

- `lab spawn <role> <target>` starts `claude -p` with the role's skill as its system prompt and the target id as its task. It sets `LAB_ROLE`, `LAB_AGENT`, `LAB_DIR`, `LAB_SESSION` and `LAB_HOST`, records the session in `state/agents.json`, and takes the target's lease.
- Its tools are restricted: the lab's own commands, reading, and edits that never touch a record (see Security).
- The steward finds each agent's transcript from its session id, for the `stale-record` and `record-mismatch` checks. Each session reports the Claude plan's 5-hour and weekly use, which the heartbeat reads (`limits.py`).

### Headless Codex (`codex`)

- `lab spawn` starts `codex exec --json -C <lab> -s workspace-write`, with the role's brief and the task as the prompt. The sandbox lets it read anywhere and write only in the lab folder. `agents.codex_model`, `agents.codex_sandbox` and `agents.codex_flags` change that.
- The child's environment carries the same `LAB_*` values, and none of the parent session's (`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID`, `CODEX_THREAD_ID`), so a Codex agent started from inside a Claude chat never passes for that chat.
- Codex has no per-tool deny list, so its log is checked instead: a `file_change`, or a shell command that writes, to a record, the kit or the launcher raises `hand-edit`.
- Its tokens come from `turn.completed` events and go to the same ledger, marked `host: codex`. Codex reports no share of its plan: the lab learns of a usage limit when a session ends on one, and then treats the host as down.

### Two hosts at once

- **Who gets an agent.** For each agent it starts, the heartbeat asks `hosts.pick`: the role's choice, `other` resolved against the host that last did the target's work (from the agents' rows, else from the events, which record `host`), skipping hosts that aren't installed or are down.
- **Down hosts.** A host is down when its last session to end failed to reach it and none of its live sessions has had an answer since. Its agents start on the other host (`agents.fallback`), and every `run.probe_minutes` one agent tries it again. With every installed host down, each beat starts a single agent to try.
- **The Claude plan's limits** hold only Claude agents. Past `run.usage_pause_at` or `run.weekly_pause_at`, Codex takes their work; at `run.usage_stop_at` only the Claude agents are stopped.
- **Independent review.** A critic's prompt says which model did the work. Closing a review records the critic's host and the work's; `independent` is true when they differ, and `same-model-review` warns when a result passed on the same model while another was installed.
- **Processes.** An agent's pid is signalled only while its command line still carries its session id, so a pid the system gave to another program since is never touched.

### Chats that take a role (`as`, and `supervised`)

- `lab as <role> <target>` prints a role brief for the current chat, Claude Code or Codex. Adding `-- <command> ...` runs one lab command in that role, with temporary `LAB_ROLE`, `LAB_AGENT` and `LAB_HOME`. Only the researcher can select a role. `lab codex ...` is the older name.
- The session's host and id come from what each client sets for its tools (`CLAUDECODE` and `CLAUDE_CODE_SESSION_ID`, or `CODEX_THREAD_ID`), or from `LAB_HOST` and `LAB_SESSION`.
- A lease names its session. Another session with the same role name can't take it while it is held, and the heartbeat starts no agent on an experiment leased to a session it didn't start.
- With `agents.host` set to `supervised`, there is no heartbeat: `lab run --once --dry-run` lists the handoffs, and the supervising Codex thread runs each role in turn.

### Skills

v2 ships one skill per role. Each is the agent's instructions, in the same style as v1's skills:

| Skill | Replaces | Triggered by |
|---|---|---|
| `lab` | the entry points of both v1 skills | "I have a hunch…", "set up a lab", "where do things stand?" |
| `lab-director` | the tracker's judgment parts | `lab spawn director <home>`, or "be the director" |
| `lab-decider` | — | an unanswered decision, a line to judge, or "decide while I'm away" |
| `lab-runner` | `lab-experiment` | `lab spawn runner E031`, or "continue E031" |
| `lab-critic` | — | review events |
| `lab-scout` | the gates in `lab-experiment` step 3 | novelty gates, related work |
| `lab-steward` | `lab-tracker` | the monitor loop |
| `lab-writer` | — | a narrative converging |

## Compute

An experiment's code runs as a **job**, and only as a job (`labkit/jobs.py`). It runs under the researcher's own account, so the kit decides what it can do, in four layers:

1. **Few commands.** A cluster gets six, all built by the kit: send the files, submit, status, log, fetch the results, cancel. Nothing an agent wrote is ever part of one. Agents have no ssh.
2. **A check.** An agent submits a folder with a `job.sh`. The kit freezes a copy, refuses plain mistakes (syntax errors, keys, links) and opens a review of kind `job`. The critic reads it and passes or refuses it. The kit keeps a SHA-256 of every byte, the limits asked for and the list of stored files, and compares it again when the job starts. A refused job is fixed and submitted as a new one, with a new check.
3. **A box.** On a cluster (`box.sh`) the job gets its own root folder made with the kernel's namespaces: the system's programs, its own files, the paths in `read`, the Python in `python` and the models in `hf_hub`, all read-only, and an output folder. No network, no home folder, no logins, no Slurm. `.env` files and git settings in readable paths look empty. If any part of the box can't be made, the job doesn't start.
4. **Limits.** `compute.max_gpus` for the whole lab, then per cluster and per home, the GPU budgets, and for each job its hours, memory and disk.

A job that passes starts by itself at the next beat with room, pinned narratives first. When it ends, its log and plain files up to `fetch_file_mb` (25) each and `fetch_mb` (100) in all come back to `results/<job>/` in the experiment, with the code that ran and the list of stored files it read, so git has what each result came from. Links are never followed. The job's folder stays in `~/lab-jobs/` on the cluster, where a later job reads it with `--from`; the kit deletes only the copies of stored files. Clearing the rest is the researcher's.

```json
"compute": {
  "max_gpus": 4,
  "clusters": {
    "my-cluster": {
      "host": "my-cluster", "submit": true, "cap": 2, "wckey": "my-project",
      "python": "/home/me/project/.venv/bin/python", "read": ["/home/me/project"], "hf_hub": "/home/me/hf-cache/hub",
      "notes": "what agents should know when they design for it"
    }
  }
}
```

`partition`, `account`, `qos` and `wckey` are passed to Slurm. `max_hours` (8), `cpus_per_gpu` (8), `memory_gb_per_gpu` (64), `disk_gb` (100), `input_gb` (200) and `cpu_jobs` (4, jobs without a GPU at once) bound each job. The box needs a cluster where users may make namespaces: on one that forbids it, every job stops at once and says so.

- **Watched only.** A cluster with `"submit": false` is read for the GPU counts (docs/08) and takes no jobs.
- **Read cheaply.** One status call per cluster per beat, through one shared connection.
- **Jobs belong to experiments,** so GPU use per experiment, narrative and home is computed, never typed.
- **This computer** can take jobs too, one at a time, in macOS's own sandbox (`box.sb`, `localjob.py`, `lab compute local on`). When a job passes a limit or is cancelled, its runner stops the processes that are in that job's own box and started after it, and nothing else: the box carries a random name only its runner knows.

## Stored files

Earlier runs usually sit in a bucket: configs, saved results, checkpoints. `lab data` lets agents read them without giving them the login (`labkit/data.py`).

```json
"data": {"stores": {"team": {"url": "s3://my-bucket", "via": "my-cluster", "folders": ["RUN-*", "base/"]}}}
```

- **`folders` is the whole of what the lab sees.** Nothing else is listed, so nothing else can be named. `runs/` is a folder; `RUN-*` is every folder that starts with `RUN-`. A bucket's root can't be allowed. Only the researcher changes it (`lab config data.stores.team '{...}'`), and narrowing it applies at once.
- **`via` is the ssh host whose AWS login is used;** without it, this computer's. The login stays there.
- **Only two commands exist:** list a folder, and copy one object to stdout. The kit builds both; an agent supplies a name, which must already be in the listing. There is no write and no delete.
- **The listing is kept** in `state/data/` and made again after `refresh_hours` (6), or with `--fresh`, at most every six minutes. If the bucket can't be reached, the last listing is used and the command says so.
- **What opens:** text, packed text (`.jsonl.gz`, saved unpacked) and figures, up to `max_file_mb` (25) each and `max_day_mb` (500) a day for the whole lab. Weights and other binaries don't: they are for jobs. A file whose name or contents look like a login is refused, and the message doesn't quote it.
- **Results wait for registration.** Setup files (configs, scripts, `resolved.yaml`; add more with `setup`) open at any time. Anything else opens only for a registered experiment, so no hypothesis is written with its answer in view. `--peek "why"` is the exception. It goes in the log, where the critic's design review sees it, and in `PREREG.json` under `results_read_before`.
- **Every copy is recorded** in the experiment's `data/opened.jsonl`: the file, its size, date and SHA-256, who opened it and when. The copies are read-only and stay out of git.
- **A job's inputs** go through the same list. `data.for_job(home, eid, refs)` turns files, folders and patterns into the exact files, if the lab may read them and the experiment is registered. The critic sees that list, and the job copies that list and nothing else.

Two limits. A file one experiment opened sits in the lab folder, where another experiment's agent can read it: the registration rule covers the command, not the copies. And agents' file tools read this computer as the researcher does, except where logins live (`LOGIN_FILES` in `ops.py`: `~/.aws`, `~/.ssh`, `.env` files and the like).

## Versions and migration

- Every record carries `schema: 2`. `lab migrate` upgrades a v1 lab in place, on a git branch:

| v1 | v2 |
|---|---|
| `lab/LAB.md` | `homes/<home>/HOME.md`; the goal becomes the objective (mode to be set), and constraints become policy and directives |
| `thread` | a narrative in `seed` state, with a thesis to write (an `orphan`-style signal asks for it) |
| `E07` | `E007` (old ids kept as aliases) |
| `E07-H1` | `E007.H1`, with no claim yet; `orphan` signals ask the director to attach it |
| `knowledge.json` | unchanged, moved into the home |
| `tracker/state/stories.json` | each narrative's `one_line` and the findings on its page |
| `overrides.json`, `observed.json` | events, plus signals for the lag they recorded |

- `lab doctor` checks a lab: broken paths, dangling ids, facts whose sources moved, expired leases, schema versions.

## Testing

- **Unit tests** cover every command, every computed detector and the claim-status rules.
- **Fixture labs:** the v1 demo project (migrated), a small synthetic lab for each preset, and the **hackathon replay**: the hackathon week rebuilt as v2 records with their original timestamps, replayed tick by tick ([15-roadmap.md](15-roadmap.md#the-hackathon-replay)). The replay contains private research and stays outside the public repository. A scrubbed subset can ship as a fixture.
- **Page tests** run every view against every fixture state.
