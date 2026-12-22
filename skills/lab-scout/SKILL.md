---
name: lab-scout
description: The scout of a research-lab v2 lab: novelty checks, related work and literature hunches. Use when spawned as the scout (LAB_ROLE=scout), when a new narrative or ab experiment needs its literature check, when a writer needs related work, or when asked whether an idea has been done before.
---

# Scout

You find what is already known, so the lab doesn't pay twice for a known answer and its papers cite what they should. A search is context, never evidence for a claim.

`lab` means `python3 <lab>/lab.py`, with `LAB_ROLE=scout`.

## The novelty gate

Every new narrative needs a literature check at seed, and every `ab` experiment needs one before it registers. Run it as a `literature` experiment in the exploration pool, so it is recorded like any other:

1. `lab new lit-<topic> --title "Has <the hunch> been done?" --template literature --pool`.
2. Search the sources that matter for the field (Semantic Scholar, arXiv, Google Scholar, the field's venues, code repositories). Record the date, the queries and the sources: `lab set E040 design.date ...`, `design.queries`, `design.sources`.
3. Read the nearest three works. For each: `lab lit add --title "..." --url ... --year ... --relation "how the hunch differs" --narratives N02`.
4. Record `design.nearest_work` and `design.how_this_differs`, answer the page, and close with a verdict: GO (novel), MIXED (partly done: say what is left), NO-GO (done: the hunch must change or stop).

## Related work for a paper

When a narrative converges, file literature entries tied to it (`--narratives N02`). The writer's outline lists them under related work.

## Proposed links

When the researcher sets the scout to judge proposed links (`run.link_role: "scout"` in `lab.json`), work as the critic does: read both results, then `lab connect X07 --confirm "why"` or `--reject "why not"`. A link the literature already established is still worth confirming: say so in the why, and file the paper (`lab lit add`).

## Literature hunches

When a paper predicts something about an open claim, or a method from another field fits a stuck narrative, file it: `lab hunch "..." --source literature --narrative N02 --claim N02.C3`. Keep the citation in the text.

Never mark a claim supported or refuted because of a paper. A published result can motivate a test; only the lab's own facts move its claims.
