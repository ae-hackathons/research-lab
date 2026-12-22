# From narrative to paper

Every narrative ends in a document. A narrative that stands produces a paper. A narrative that is dropped produces a null-result note. Both are built from the same ledger, by the writer, with every number tied to a fact.

At the hackathon, the paper-shaped work began after the experiments were done. One entry went through 35 numbered drafts in four days, and summaries drifted from the records: "two registered misses" where there were four, and "every test was registered" where some were post hoc. In v2, writing starts when the narrative starts to converge, the draft is rebuilt whenever a fact changes, and the tools catch drift before a reader does.

## The stages

| Narrative state | Writer's stage | What exists |
|---|---|---|
| `seed`, `active` | none | The arc in the narrative: claims in telling order, with a figure named for each |
| `converging` | **outline** | `paper/OUTLINE.md`: sections mapped to claims, the figure plan, a related-work list from the scout, the open gaps marked |
| `standing` | **draft** | `paper/PAPER.md`: a full draft, with figures built from facts, the number check and scope lint passing, and the critic's review answered |
| `complete` | **final** | The approved draft, exported (markdown, LaTeX, PDF), and a tagged git commit |
| `dropped` | **null note** | `paper/NULL.md`: one page (below) |

## Built from the ledger

The paper's structure comes from the narrative, so the paper cannot quietly claim more than the narrative does:

| Paper part | Source |
|---|---|
| Title, abstract | Thesis, one line, and the claims' headline facts |
| Introduction | Why it matters, the objective, and the scout's related work |
| One section per core claim | The claim, its experiments (design from their pages), its facts, its figure |
| Supporting results | Supporting claims, shorter |
| What didn't hold | Cut and refuted claims, registered misses listed by id, and thesis history. These stay in: they are what makes the rest believable |
| Limits | The claims' scopes and the experiments' "What doesn't it show?" answers |
| Methods appendix | Templates, pre-registrations, ladders, instruments |
| Contributions | Contributors, from the experiments |

## Numbers are bound to facts

The writer never types a number. The draft cites facts, and the build step fills them in:

```markdown
Training the self-report on the model's own consistency raises self-knowledge AUROC by
{{E026:auroc_gain}} ({{E026:auroc_gain.ci}}), in {{E026:auroc_gain.seeds}} of 4 seeds.
```

builds to

```markdown
Training the self-report on the model's own consistency raises self-knowledge AUROC by
+0.215 (95% CI +0.185 to +0.245), in 4 of 4 seeds.
```

- **Building.** `lab paper build N01` resolves every fact reference, renders the figures from the facts they name, and writes `paper/build/`.
- **When a fact gets a new version,** the paper rebuilds and the change appears as a diff for the writer and the critic to read. A changed number can't slip through unseen.
- **Bare numbers fail the check.** A number in the prose that isn't a fact reference, and isn't a citation, a year, a section number or a count the writer marked as such, fails the number check.

## The scope lint

The scope lint reads the draft against the ledger and catches the slips that compression causes:

| Check | Example it catches |
|---|---|
| **Quantifiers** | "every test was registered" when the ledger has post hoc results; "all models" when the claim covers 4 of 6 |
| **Counts** | "two registered misses" when the registered misses listed in the ledger number four |
| **Scope words** | "language models" when the claim's scope is "Qwen and Llama, 0.5B–1.5B" |
| **Registration status** | A post hoc or exploratory result described as predicted or registered |
| **Hedge loss** | A qualifier that is in the claim (such as "weak", "one seed", "exploratory") but missing from the sentence that states it |
| **Imports** | A sentence that matches another narrative's paper but has no fact or claim behind it in this one |

The lint runs on the paper, and also on everything derived from it: the abstract, a form description, a talk script, a summary. Each derived text is checked against the ledger, not against the paper, because summaries of summaries drift furthest. The hackathon's undercount sat in exactly such a summary.

## Review before approval

When a narrative reaches `standing`, the critic reviews the draft as a skeptical reviewer would:

- the strongest alternative explanation for each core claim, and whether the paper rules it out;
- the missing control or comparison a reviewer would ask for first;
- the claims a reader would most likely over-read;
- whether the title and abstract claim more than the body.

Every point the writer can't answer in text becomes a hunch against the claim it concerns, and the narrative goes back to `converging` if the point threatens a core claim. Review rubrics can be tuned per venue (a workshop, a main conference, a hackathon's judging criteria).

## Attribution

Before a draft goes to the researcher, the attribution check reads the contributors of every experiment behind each core claim:

- what share of the core evidence comes from external contributors (others' data, code or results);
- whether every external source is cited;
- a warning when the paper's main result rests mostly on someone else's work.

At the hackathon, one entry was archived after submission because it "shows another person's results more than ours". The attribution check would have raised that before the entry was written.

## Approval and what follows

- **The researcher approves** (always L0), from the paper view: read, comment, approve or send back. Comments become writer tasks or critic points. `lab paper approve` refuses until the narrative is standing, every reference resolves, the number check and scope lint pass, and the critic's paper review is closed with a pass.
- **After approval:** the claims become `holds` knowledge entries, the narrative becomes `complete`, and the paper is exported. `paper/APPROVED.json` records the git commit of the records it stands on.
- **Submitting or publishing** is a separate L0 action. The lab prepares what a venue needs (a PDF, a form's fields, a 2-page version, a video script), runs the scope lint on each piece, and leaves the sending to the researcher.

## Deliverable types

A home's `deliverable` picks the writer's template:

| Deliverable | What the writer produces |
|---|---|
| `paper` | A full paper: abstract, introduction, results by claim, limits, methods, references |
| `submission` | A hackathon or competition entry: a 2-page write-up, the form's fields, a video script with a timing for each block |
| `report` | An internal report: a one-page summary, then results by claim, then the decisions it asks for |
| `memo` | One page: the thesis, the evidence in five bullets, what to do next |
| `artifact` | Documentation for a benchmark or tool: a datasheet, usage, validation |

## The null-result note

A dropped narrative still taught the lab something. Its note is one page:

1. **What we thought:** the thesis, the claims and the priors.
2. **What we did:** experiments, one line each, with their verdicts.
3. **What we found:** facts, including the registered misses.
4. **Why we stopped:** the signal and the move, in plain words.
5. **What survives:** the hunch, steelmanned, and the next sharper test if anyone takes it up.
6. **Lessons about method.**

Null notes are searchable like everything else, and the `known-fail` detector reads them. A dead end has to be paid for only once.
