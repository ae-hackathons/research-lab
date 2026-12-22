# Vision: the researcher in the supervisor's chair

## The problem

Agents made experiments cheap, but they did nothing for the researcher's attention.

At the AE alignment hackathon (December 7–12, 2026), one researcher ran about two dozen Claude sessions over four days. Together they produced 42 experiments, 335 hypotheses and 916 logged events. The research was good: three entries went in, with pre-registered predictions and honestly reported misses. But every message passed through the researcher. Sessions waited on answers. The tracker relayed decisions by hand. Ideas piled up in a 39 KB notes file and none was ever adopted. The dashboard grew until no one could read it.

Giving ten agents ten hunches does not scale a researcher. It gives the researcher ten times as many questions to answer.

## What this lab is

This lab is a research runner and tracker. Agents do the research continuously, inside directions the researcher sets. The researcher does four things:

- sets the objective, the bar and the limits;
- brings hunches and taste;
- decides what only they can decide;
- approves anything that leaves the lab.

The lab does everything else: it designs tests, runs them, catches flawed experiments, drops dead ends, proposes the next angle, links findings, keeps the records and drafts the paper. It also shows its work, so the researcher can check any piece of it in a minute.

## From hunch to paper

```
 hunch ─▶ narrative ─▶ claims ─▶ experiments ─▶ facts ─▶ claims move ─▶ narrative stands ─▶ paper
   ▲                                  │                       │
   │                                  ▼                       ▼
   └──────── auto-hunches ◀── gaps, connections, dead ends, anomalies (detectors)
```

1. **A hunch arrives**, from the researcher or from the lab itself.
2. **It joins a narrative**: a story the lab is trying to establish, written as a thesis plus the claims it needs. Or it starts a new narrative, or it waits in the inbox.
3. **Experiments move specific claims.** Each one is built from a template, pre-registered and run in baby steps.
4. **Results become facts**: named numbers with a source. Facts settle the registered hypotheses, and the hypotheses move the claims.
5. **Monitors watch every step.** Flawed designs go back for repair. Dead ends are dropped, and every drop names the next, sharper test.
6. **Gaps, contradictions and links between narratives produce new hunches**, which feed back into step 1.
7. **When every core claim of a narrative stands, the lab drafts the paper** from the claim ledger, and the researcher approves it. A narrative that fails ends in a short null-result note instead. Either way, the narrative ends.

## Principles

1. **Narrative first.** Work exists to establish or refute a claim. An experiment needs a narrative, or a place in the small exploration pool. A hypothesis needs a claim.
2. **Everything ends.** Narratives are completed or dropped. Explorations graduate into a narrative or close. Every ending writes a document and records what it taught.
3. **Bounded by design.** Every list, field and queue has a limit. At the limit, the lab summarizes, splits or queues. Nothing is allowed to just grow.
4. **The researcher's attention is the scarcest resource.** Ask rarely and ask well: give the options, a recommendation, and a default that applies if no answer comes.
5. **Verify, don't copy.** Every number anywhere is a fact with a source. Summaries are checked against the ledger.
6. **Kill the test, not the hunch.** Dead ends are caught early and dropped without ceremony. The hunch behind a dead end is steelmanned before it is retired, and retiring a hunch is the researcher's call.
7. **Predictions before data.** Pre-registration, deciding controls and baby steps stay at the core.
8. **Plain words on top, detail underneath.** Every experiment and every narrative has a page that answers a few basic questions in plain language. The detail sits one click below and stays out of the way.
9. **One writer per file.** That is how many agents run in parallel without overwriting each other.
10. **Configurable, not hard-coded.** Objectives, page questions, templates, policy and limits all belong to a home. The same program can run a hackathon, a year-long research program or a search for links between two fields.

## What it is not

- **Not an autonomous scientist.** The researcher owns the objective, the taste, and everything that leaves the lab.
- **Not a hyperparameter sweeper.** It runs questions, not grids. A sweep is one template among many.
- **Not a notebook or an experiment logger.** It uses those tools, and records what their results mean.
- **Not tied to one field.** It is built for empirical ML research first. Templates and page questions carry it to other fields.

## Who it's for

- A researcher with more ideas than hours, who wants agents to run with those ideas safely.
- A hackathon team that has to turn a week of experiments into a submission.
- A lab running a continuous program with several lines of work open at once.
- Anyone looking for links between two bodies of work.

## A day in the chair

**08:00.** The brief lists four things since yesterday:

- N02 is *converging*: 3 of its 4 claims are supported.
- E031 was dropped because its control explained the effect. Its next, sharper test is queued.
- Two auto-hunches wait in the inbox.
- One decision is due: run E034 at 7B? It needs your OK, and the default is *no* at 14:00.

**08:05.** You approve the 7B run, reject one hunch and type in a new hunch of your own. That's it for the morning.

**During the day.** Runners work. The critic blocks a design that had no deciding control. The director pauses N04: its budget is spent and none of its claims moved. It asks you whether to extend or drop N04; your policy lets it default to *drop* at 18:00.

**18:30.** N02 stands. Its draft is in `N02/paper/`, and every number in it links to its source. You read it in the evening.

## Where to go next

- [02-lessons-from-the-hackathon.md](02-lessons-from-the-hackathon.md): what broke, with numbers, and what each lesson changed.
- [03-concepts.md](03-concepts.md): the vocabulary.
- [09-supervision.md](09-supervision.md): what the chair looks like in practice.
