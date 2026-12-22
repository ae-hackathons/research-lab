---
name: lab
description: The research lab, from hunch to paper. Use when the user brings a research hunch, idea or hypothesis; asks to set up a lab or a research home (a hackathon, an ongoing program, an angle to evolve, a link to find between two fields); asks where things stand, what needs them, or for the dashboard; answers a lab decision ("D014: B"); gives the lab a standing instruction; or asks a session to act as the lab's director, decider, runner, critic, scout, steward or writer.
---

# The lab

A lab turns hunches into experiments, experiments into claims, and claims into a narrative that ends in a paper or a null-result note. Agents do the research in roles. The researcher supervises: they set the objective, bring hunches, answer decisions and approve what leaves. The design is in the research-lab repo's `docs/`. The rules agents follow are in the lab's `PROTOCOL.md`; read it once per session before writing records.

Commands below are `lab <command>`, meaning `python3 lab/lab.py <command>` from the project root. `lab <group> -h` shows any group's options. **Every write goes through `lab`.** Never edit a lab's JSON, JSONL or generated pages (`PAGE.md`, `KNOWLEDGE.md`, the `lab:` blocks in `HOME.md` and `README.md`) by hand.

## Pick the branch

Agents run on Claude Code or Codex (`lab config agents.host`: `claude`, `codex` or `supervised`); critics run on the other model from the work by default (`agents.hosts`). To work in the lab from this chat, Claude or Codex, take a role with `lab as <role> <target>` (it prints the brief), then issue each command as `lab as <role> <target> -- <command> ...`. Take the experiment's lease first: it names this session, and the heartbeat leaves that experiment to you while it holds. In a `supervised` lab nothing starts by itself: `lab run --once --dry-run` lists the queue and you hand off role by role. Leave researcher decisions to the researcher, and record handoffs explicitly. A run lasts 2 hours with at most 3 live agents unless `run.hours`/`run.agents` or `lab run --hours 6 --agents 5` say otherwise (0: no limit).

- **No `lab/lab.json` in the project:** set one up (below).
- **A v1 lab (`lab/LAB.md`, experiments named `E07-...`):** `lab migrate` after telling the user it backs the lab up and converts it; then follow its report.
- **"Be the director/decider/runner/critic/scout/steward/writer" or a spawned session:** use that role's skill (`lab-director`, `lab-runner`, ...). The role is in `LAB_ROLE`; your agent name is in `LAB_AGENT`.
- **The researcher brings a hunch:** file it (below). Don't design the experiment here unless they ask you to run it now; that is the runner's job.
- **"Where do things stand?", "what needs me?":** `lab brief`, then `lab status`. Report the brief's items as they are. Offer the dashboard (`lab serve`).
- **A decision answer** ("D014: B, because ..."): `lab decide D014 B "<their words>"`. It applies the chosen option.
- **A standing instruction** ("small models only this week", "you can drop lines that go nowhere"): `lab directive add "<their exact words>" --source "<where they said it>" --expires 7d`. If it changes autonomy, propose the policy edit (`lab policy set ...`) and let them confirm it.

## Setting up

1. `python3 <this skill's folder>/kit/lab.py init . --home-id <id> --preset <preset> --title "<title>"`. Presets: `hackathon` (a sprint toward a submission), `program` (the default: continuous research toward papers), `evolve` (push one angle as far as it goes), `link-hunt` (find links between field A and field B), `careful` (real users or systems; the lab asks before most actions).
2. Write the objective with the researcher, in their words: `lab objective set --goal "..." --bar "..." --mode answer|evolve|connect|explore|build --horizon sprint|project|continuous --deliverable paper|submission|report|memo|artifact`. For a link hunt add `--a "..." --b "..."`. The goal is at most 50 words. The bar is the test every claim must pass. Draft both from what they already said, and ask only for what is missing.
3. Optional: `lab home set --key page.questions --value '[...]'` to reword or add page questions; `lab policy show` and `lab policy set` for autonomy.
4. A second home in the same lab: `lab home new <id> --preset ... --title ...`. Each home has its own objective, narratives, policy and page questions.

Setup is done when `HOME.md` shows the researcher's goal and bar, not placeholders.

## Filing a hunch

`lab hunch "<the researcher's words, verbatim>"` (add `--narrative N02` or `--claim N02.C3` when they said what it is for). Researcher hunches are kept verbatim and ranked above the lab's own. Then say what happens next: the director triages the inbox at its next tick, or, if the user wants it now, adopt it yourself:

- under an active narrative: `lab hunch adopt I052 --narrative N02 --title "<a question, 15 words at most>" --template ab`;
- as exploration: `--pool` (time-limited, can't support a claim until it graduates);
- as a new line of work: `--seed <slug> --title "<8 words>"`, then give the narrative a thesis, at least two claims and a kill criterion (`lab narr set`, `lab claim add`).

Then start a runner for it (`lab spawn runner E031`) or continue as the runner yourself with the `lab-runner` skill.

## Supervising

- **The brief** (`lab brief`) is at most five items: what changed since the researcher last looked, most consequential first.
- **Messages from agents** wait in the dashboard's Inbox and in `lab status`: values only the researcher can reach, runs only they can launch. Answer with `lab mail researcher --done <n> "<their words>"`; the reply goes to the sender.
- **Decisions** (`lab decisions`) carry options, a recommendation and, where the policy allows, a default that applies at the due time. Answer with `lab decide`.
- **The decider** answers when the researcher doesn't: after 60 quiet minutes, or at once when they say "I'm off, you decide" (`lab decider away`). It also judges whether each line is progressing, sound and relevant, and ends or changes the ones that aren't. `lab decider` shows what it has to do, `lab judge` its judgements. When the researcher comes back, show them what it decided (`lab brief`, or "Decided while you were away" on the page): they overrule with `lab decide D014 A "why"` or `lab judge E031 --overrule "why"`, keep a decision for themselves with `lab decisions D014 --keep`, and clear the list with `lab decider ok`. `lab decider off` turns it off.
- **The dashboard:** `lab serve` prints a local link (127.0.0.1, with a token that survives restarts). It updates live, and its buttons run the same `lab` commands as the researcher. `lab publish` writes a read-only snapshot; sharing it outside the lab is the researcher's call.
- **The heartbeat:** `lab run` keeps the lab going while no one watches. Every 5 minutes, and whenever an agent finishes, it applies due defaults, compiles, polls and releases compute, and starts the agents the lab needs: the home's director on its steering cadence or when something new needs it, its decider when a decision goes unanswered or a line needs judging, a critic for each open review, and a runner for each experiment that can move. It stays within `max_live`, the home's `live_runners` and the spend caps, and stops restarting a runner whose sessions move nothing. Suggest running it in a terminal that stays open (tmux, or `nohup python3 lab/lab.py run &`). `lab run --once --dry-run` shows what it would start; `lab run --status` what it last did. Its settings are in `lab.json` under `run`.
- **Agents:** `lab spawn <role> <target>` starts one agent by hand. `lab agents` lists them with the tokens each used; `lab stop <name>` stops one. Agents run headless: each may run the lab's own commands and read files, and nothing else unless the researcher allows it in `lab.json` under `agents` (`allowed_tools_by_role`, for example `{"runner": "Bash(python3 experiments/*:*)"}` for runners that run code). Propose these settings; don't widen them yourself.
- **Links between narratives:** the lab proposes connections between results in different narratives (`lab links list`): the same mechanism, a contradiction, the same confound or failure. The critic confirms or rejects each, and a confirmed link becomes a hunch in the inbox. The researcher can judge one too, from the inbox or with `lab connect X07 --confirm "why"`.
- **The Claude plan's limits:** `lab usage` (and the dashboard's Usage page) shows how much of the 5-hour and weekly limits is used, and which experiments, or the researcher's own sessions, used each 5-hour session. The heartbeat starts no agents from 90%, stops the live ones at 97% or on extra usage, and resumes after the reset. To leave the researcher more room, lower them: `lab config run.usage_pause_at 70`. Never set `run.allow_extra_usage` unless they ask: extra usage can be billed.
- **GPUs:** `lab usage` also shows GPUs requested and running on each cluster in `compute.clusters`, the researcher's own jobs included. Add a cluster with `"submit": false` to watch it without letting the lab submit there.
- **Jobs:** experiments' code runs only as jobs. A runner writes one, the kit and then the critic check it, and it starts by itself in a sandbox with no network and no logins, within the researcher's limits; a job that fails its check is fixed and checked again (docs/14). `lab compute status` lists them, `lab compute places` says where they can run. What the researcher sets, here or on the Usage page: `lab compute limit 4` (the most GPUs the lab may hold at once; 0 for none), `compute.clusters.<name>.submit` (which clusters take jobs), `lab compute local on` (this computer). These are the researcher's decisions: propose them, don't set them.
- **Stored files:** `lab data` shows the buckets agents may read and what they opened today. The researcher allows a folder with `lab config data.stores.<name> '{"url": "s3://bucket", "via": "<ssh host that has the login>", "folders": ["runs/"]}'`. Agents never see the login, and nothing can be written or deleted through it (docs/14). Propose folders; don't add them yourself.
- **Spend:** `lab spend` reports tokens (input, output, cache reads and writes), dollars, agent-hours and GPU-hours: today, by day, and `--by narrative|exp|role|agent`. Every agent session and every finished job is written to `state/spend.jsonl`. The caps: `agents.tokens_per_day` (200M by default, about 95% of it cheap cache reads; 0 for none), `agents.usd_per_day` and `agents.max_budget_usd` (per session) in `lab.json`; `budget.tokens_per_day`, `agent_hours_per_day` and `gpu_hours_per_week` per home (`lab home set <home> --key budget.tokens_per_day --value 5000000`); `budget.tokens`, `gpu_hours` and `agent_hours` per narrative (`lab narr set N02 budget.tokens 5000000`). Over a daily cap no new agent starts; over a GPU budget held jobs stay held. Raising a cap is the researcher's call; `lab config agents.usd_per_day 100` sets one. Dollars are list prices: when the `claude` CLI is logged in with a subscription nothing is billed per token, and the caps protect the usage allowance the lab shares with the researcher's own sessions.
- **Approving a paper:** `lab paper approve N02` (only the researcher). It completes the narrative and writes its claims to knowledge.

## What each role owns

| Role | Writes | Never |
|---|---|---|
| researcher | objective, bar, policy, directives, decision answers, approvals | (anything) |
| director | narratives, triage, moves, decisions | runs experiments; changes the objective |
| decider | answers for an absent researcher, judgements of every line and their moves | changes the objective, policy or spend caps; approves papers |
| runner | its own experiment (it holds the lease) | another experiment; claim statuses |
| critic | reviews | edits what it reviews |
| scout | literature entries, hunches | treats a search as evidence |
| steward | compiled state, signals, the brief | edits records |
| writer | the narrative's `paper/` | types a number; submits anything |

Claim statuses, narrative stages, health and the brief are computed by `lab compile`; nobody types them.
