# research-lab v2: design

**Status:** design draft, December 14, 2026. Nothing here is built yet. The skills in `skills/` are v1 and keep working.

v1 turned one hunch at a time into a careful, pre-registered experiment, and showed them all on one dashboard. A week of real use at the AE hackathon (about two dozen sessions, 42 experiments, 335 hypotheses in four days) showed what it lacked. It had no idea of what the experiments were *for*. So it couldn't prioritize, finish, summarize or stop anything, and the researcher became the bottleneck.

v2 is a research lab in which agents run the research continuously, within directions the researcher sets, from hunch to paper:

- **Narratives** are claim-shaped stories with a finish line. Every experiment serves one, and every narrative ends in a paper or a null-result note.
- **Homes** let one lab run several programs at once, each with its own editable objective, page questions, templates and policy.
- **Templates** cover every kind of experiment, each with the same plain-words page on top.
- **Monitors** detect flawed experiments and dead ends, and the lab corrects itself with named moves.
- **Auto-hunches** come from gaps, connections, contradictions and failures, and are pulled in by the claims they would move.
- **The researcher supervises.** An autonomy policy, directives, decisions with defaults and a five-item brief keep the researcher's attention for what only they can decide.
- **An interface that stays readable** at ten times the hackathon's scale.

## Reading paths

- **Deciding whether this is for you (researchers):** [01](01-vision.md) → [02](02-lessons-from-the-hackathon.md) → [06](06-experiments.md) → [09](09-supervision.md) → [13](13-interface.md).
- **Setting up a research program:** [03](03-concepts.md) → [04](04-homes-and-objectives.md) → [05](05-narratives.md) → [07](07-templates.md) → [09](09-supervision.md).
- **Building it:** all of them in order, with [08](08-agents.md), [14](14-architecture.md) and [15](15-roadmap.md) as the working spec.

## The documents

| # | Document | What it covers |
|---|---|---|
| 01 | [Vision](01-vision.md) | The problem, what the lab is and isn't, principles, a day in the supervisor's chair |
| 02 | [Lessons from the hackathon](02-lessons-from-the-hackathon.md) | What held up and what broke at the hackathon, with numbers, and where each lesson went |
| 03 | [Concepts](03-concepts.md) | The vocabulary, the object model, ids, the rules that hold it together, lifecycles |
| 04 | [Homes and objectives](04-homes-and-objectives.md) | Several research programs in one lab; editable, versioned objectives; modes; presets; customization |
| 05 | [Narratives](05-narratives.md) | Thesis, claims ledger, computed claim status, lifecycle, the completion rule, the exploration pool |
| 06 | [Experiments and the experiment page](06-experiments.md) | The basic-questions page and how to customize it; lifecycle, hypotheses, facts, leases, word budgets |
| 07 | [Templates](07-templates.md) | A catalog of 16 experiment kinds, what each one declares, and an example template file |
| 08 | [Agents](08-agents.md) | Director, decider, runner, critic, scout, steward and writer; their loops, coordination and file ownership |
| 09 | [Supervision](09-supervision.md) | Autonomy levels, directives, decisions with defaults, the attention budget, the brief |
| 10 | [Monitoring and pivots](10-monitoring-and-pivots.md) | Detectors for flaws, dead ends and drift; moves; guards against giving up too early or going on too long |
| 11 | [Auto-hunches](11-auto-hunches.md) | Generators, provenance, scoring, triage, limits |
| 12 | [From narrative to paper](12-from-narrative-to-paper.md) | Writing stages, numbers bound to facts, the scope lint, review, attribution, null-result notes |
| 13 | [Interface](13-interface.md) | Principles, scale targets, views with wireframes, what changed from v1 |
| 14 | [Architecture](14-architecture.md) | Files, the `lab` command, compile and detect, the local interface, publishing, agents, compute, migration |
| 15 | [Roadmap](15-roadmap.md) | The hackathon replay as an acceptance test, phases with exit tests, open questions |

## Conventions in these documents

- Ids follow [03-concepts.md](03-concepts.md#ids): `N02` narrative, `N02.C3` claim, `E031` experiment, `E031.H1` hypothesis, `E031:name` fact, `I052` hunch, `K07` knowledge, `S118` signal, `D014` decision, `R03` directive.
- Examples come from the hackathon wherever possible, because real cases show the design's limits better than invented ones. Examples from an `asr` home are illustrations.
- "The researcher" is the person who owns a home. The system's roles are named by what they do: director, decider, runner, critic, scout, steward, writer.
