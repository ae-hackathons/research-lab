# Roadmap

How to get from v1 (two skills and a tracker) to v2 (the lab described in these documents) without stopping research along the way. Each phase is usable on its own and has an exit test. Most exit tests run against the hackathon replay.

## The hackathon replay

The best test of v2 is the week that broke v1. The replay rebuilds the hackathon as v2 records:

- the 42 experiments, the 335 hypotheses and the 916 events, from the tracker's content file;
- E01–E06, from the lab;
- the researcher's messages and decisions, from the transcripts;
- the three entries' claims, from their ledgers and write-ups.

The replay then feeds the records to v2 in their original time order, tick by tick, and checks what v2 would have done.

| The replay must show | Because at the hackathon… |
|---|---|
| Every default view fits one screen at the replay's peak (December 8) | the page was unreadable |
| The 18 experiments with no thread are attached to a narrative or forced through the pool's graduate-or-close rule | they drifted |
| `value-ties` fires on the 1.0000 self-check probabilities | it took a careful read to find them |
| `scope-drift` catches "two registered misses" against a ledger of four | the slip reached a submitted form |
| `amendment-storm` and `hypothesis-sprawl` fire on A1 and A7 | they reached 34 amendments and 63 hypotheses |
| The connection generator files "cue words, not observation" as a hunch within one tick of its third supporting result | it was ranked only after the week |
| The narratives v2 forms resemble the three entries that were submitted | the entries were assembled by hand |
| The researcher is asked at most 8 decisions per day | every question went to the researcher |

The replay stays outside the public repository because it contains private research.

## Status (2026-12-14)

v2 is built on branch `v2`. All ten open questions below were answered with their recommendations.

| Phase | Built | Exit |
|---|---|---|
| 1 Records | Yes | **Met.** The v1 demo and its tag-v1.0.0 copy migrate and pass `lab check` (tests). New experiments need a narrative or a pool place; a fifth hypothesis is refused. Migrating the hackathon's E01–E06 wasn't run separately: the replay covers the week's 42 experiments |
| 2 Steward and interface | Yes, with a full-rebuild compile (about 0.2 s at 300 experiments) instead of an incremental one | **Met.** The replay renders every view within its caps at all 41 ticks; the computed detectors fire on the known problems (see the table above) |
| 3 Director and supervision | Yes | **Not yet met.** The director's skill and commands exist and are unit-tested; the exit needs a live director run on the replay |
| 4 Writer and critic | Yes | **Partly met.** The scope lint catches the "two misses" slip against the four in the ledger. Rebuilding a full entry's write-up and flagging the archived entry's attribution are still to run |
| 5 Agents at scale | Yes (`lab spawn`, mail, compute adapters, held-job queue, several homes, `lab publish`) | **Not yet met.** Needs the 48-hour live run |
| 6 Breadth and trust | All 16 templates and the trust counters, yes. Judged detectors run by the steward, and detector tuning from dismissals, not yet | Needs a month of use |

The replay holds private research, so it and its report are not in this repository.

### 2.1 (2026-12-14)

- **The heartbeat**, `lab run`: the monitor and steering loops without anyone at the keyboard. It applies due defaults, compiles, polls and releases compute, proposes links, and starts directors (on their cadence, or sooner when something new needs them), critics (for reviews and proposed links) and runners (for experiments that can move), within `max_live`, `live_runners` and the spend caps. Tested with a stand-in for `claude -p`; not yet run for a day on a live lab.
- **Spend**: tokens (input, output, cache reads and writes), dollars and agent-hours from every agent session, and GPU-hours from every job, in one ledger (`state/spend.jsonl`), by agent, experiment, narrative, home and day. Caps per lab, home and narrative stop new agents and hold jobs. `lab spend` reports it; the operations view shows it.
- **Connection discovery**, `lab links`: proposed links between narratives' results, judged by the critic; each confirmed link files its hunch. On the replay's final state its first proposals are links a reader would check first (see [11-auto-hunches.md](11-auto-hunches.md#where-connections-come-from)).

## Phases

### Phase 0: design (this folder)

- **Deliverable:** these documents, read and corrected by the researcher.
- **Exit:** the open questions below are answered, and [03-concepts.md](03-concepts.md) is agreed as the vocabulary.

### Phase 1: records v2

- **Build:** homes and objectives; narratives, claims and the claim-status rules; facts; hypotheses tied to claims; word budgets and limits enforced on write; file ownership and leases; templates `ab`, `pilot`, `instrument` and `literature`; `PAGE.md` generated from the home's questions; `lab migrate`; `lab doctor`.
- **Exit:** the v1 demo project and the hackathon's E01–E06 migrate cleanly and pass `lab check`. A new experiment can't be created without a narrative or a place in the pool. A fifth hypothesis is refused.

### Phase 2: steward and interface

- **Build:** incremental compile; computed detectors; signals; the brief; `lab serve` with the Home, Narrative, Experiment, Inbox and Timeline views; page tests.
- **Exit:** the replay renders every default view within its caps at peak load. The computed detectors fire on the replay's known problems (the rows in the table above).

### Phase 3: director and supervision

- **Build:** policy and autonomy levels; directives; decisions with defaults and the attention budget; the steering tick; the completion rule and the stall choice; the hunch generators `gap`, `dead-end` and `connection`; scoring and triage; the steelman guard.
- **Exit:** in the replay, the director produces narratives that resemble the submitted entries, asks at most 8 decisions per day, and turns every drop into a named next test.

### Phase 4: writer and critic

- **Build:** the outline and draft built from the ledger; fact binding; the number check; the scope lint; the attribution check; the null-result note; critic reviews of designs, results and drafts.
- **Exit:** the writer rebuilds one hackathon entry's write-up from its ledger. The scope lint catches the "two misses" slip. The attribution check flags the archived entry.

### Phase 5: agents at scale

- **Build:** `lab spawn` and the agent host; mailboxes; the compute adapters and the held-job queue; several homes, and links across homes; `lab publish`.
- **Exit:** a live run of at least 48 hours with 10 or more agents across two homes. The researcher answers at most 8 decisions per day per home, and at least one narrative goes from seed to standing.

### Phase 6: breadth and trust

- **Build:** the remaining templates; judged detectors; trust metrics (how many defaults were reversed, drops revived, critic blocks confirmed); detector tuning from dismissals; the remaining hunch generators; deliverable templates for each venue.
- **Exit:** a home runs for a month under the `program` preset with autonomy raised on the strength of its trust metrics.

## Open questions

These need the researcher's call before or during Phase 1. Each has a recommendation.

| # | Question | Recommendation |
|---|---|---|
| 1 | **Where do agents run?** Headless local Claude Code sessions, subagents inside the director's session, or cloud sessions | Headless local sessions first. They have separate transcripts, real parallelism, and the researcher can open any of them. Keep the host as an adapter |
| 2 | **Where does the dashboard live?** Local-first with published snapshots, or a claude.ai artifact as the primary page, as in v1 | Local-first. It removes the upload cycle, the 5,000-upload cap and stale data. Publish snapshots to share |
| 3 | **One narrative, one paper?** | Yes, by default. A paper can bundle narratives (`paper.includes`) when a venue wants a broader story |
| 4 | **The default strength bar for a core claim** | Registered, 3 or more seeds, deciding control passed, and 2 families for claims about "models" in general. Homes can lower it for a sprint |
| 5 | **Do the researcher's hunches outrank the lab's?** | Yes, with a ×2 score bonus, not an absolute priority. A strong auto-hunch should still be able to win |
| 6 | **The default preset for a new home** | `program` for most homes. `careful` for any home whose experiments touch real users, real systems, or anything outside the lab |
| 7 | **Several researchers per home?** | One owner answers decisions. Collaborators can bring hunches, comment and take over experiments. Multi-owner voting waits until someone needs it |
| 8 | **Name** | Keep `research-lab`. The plugin keeps its name; the version goes to 2.0 |
| 9 | **Store for large files** | A path in `lab.json`, which defaults to `~/lab-store/<lab>`. Buckets later |
| 10 | **Python floor** | Stay at 3.9 for the CLI. Raise it only if a standard-library feature saves real work |

## What we deliberately leave out

- **A database server.** Files and git are enough at the target scale (20,000 events per home), and they keep every record readable by people and agents alike.
- **Automatic submission or publication.** Anything leaving the lab is the researcher's action, always.
- **Autonomous objective changes.** The lab can propose that the objective change, as a decision with no default. Only the researcher changes it.
- **Full automation of taste.** The lab ranks, proposes and drops. What counts as interesting stays the researcher's call, through the objective, the bar, their own hunches and their rejections, which the lab learns from.
