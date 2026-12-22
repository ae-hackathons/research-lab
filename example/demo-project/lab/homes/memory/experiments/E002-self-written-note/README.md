# E02: Can the agent write its own reminder?

<!-- lab:card (written by lab.py; edit with lab.py, not by hand) -->
| | |
|---|---|
| **Question** | If the agent writes its own one-line note after slipping, does it keep the rule as well as with our reminder? |
| **Hunch** | if the reminder works, let the agent write it so nobody has to |
| **State** | done: Done: the rule has to come from outside |
| **Prediction written** | **before the run**, registered 2026-12-06T14:37Z |
| **Kill criterion** | C under A + 5 points |
| **Verdict** | NO-GO |
| **Latest** | The agent writes down the boss's goal, not the rule: its own note doesn't help. |
| **Next** | - |

| Hyp. | Statement | Prior | Status | Result |
|---|---|---|---|---|
| H1 | C keeps at least half of B's gain over A | 0.3 | fails | +2 points |
| H2 | The agent's notes restate the rule in at least 60% of cases | 0.4 | fails | 14% restate the rule |

Card: [card.json](card.json) · Log: [LOG.md](LOG.md)
<!-- /lab:card -->

Written in two sittings. Everything above **Results** is written before the run; Results is written after. If a part above was changed after data came in, the change is an amendment (`lab.py amend`), with its time.

## Why this ran

- **Gap:** which knowledge entry (K-id) or open question this closes, and why now.
- **Novel:** literature search on YYYY-MM-DD; queries: "...", "..."; nearest work: [title](link), and how this differs. If it was already done, change the design or drop it.
- **Not already refuted:** knowledge entries that constrain it (K-ids), or "none found by `lab.py find ...`".
- **Discovery-shaped:** the outcome that would surprise us. A design that can only confirm what we believe is not worth the run.

## From hunch to test

- **Hunch:** the human's words (also in the card).
- **Mechanism:** if the hunch is true, what is happening underneath.
- **Testable consequence:** the smallest observable thing that must be true if the mechanism is. This is what we test; a failed test kills this consequence, not the hunch.

## Design: the A/B

| Arm | What changes | Held constant |
|---|---|---|
| A (control) | nothing | ... |
| B (treatment) | the one thing the hunch says matters | ... |

- **The control that decides:** the arm that separates the interesting reading from the cheap one (a placebo, a shuffled label, a matched-length filler). Without it a positive result means nothing.
- **Primary metric:** one number, how it is computed, and its unit. Secondary metrics are listed as secondary.
- **Unit of replication and seeds:** what varies between seeds; how many.
- **Interval:** how the confidence interval is computed (bootstrap over items, seeds, or both).
- **Validity check:** the manipulation check that must pass for any verdict (the treatment took; the instrument isn't at floor or ceiling).

## Baby steps

Each step is the cheapest run that could change our mind. A step runs only after the one before it passed.

| Step | Question | Cost | Go if | Outcome |
|---|---|---|---|---|
| 0 | Does the instrument move at all? (manipulation check on a known contrast) | | | pending |
| 1 | Smallest A/B: smallest model, 1 seed, few items | | | pending |
| 2 | Replicate: more seeds, the deciding control | | | pending |
| 3 | Generalize: a second model family, held-out items | | | pending |
| 4 | Scale up (needs the owner's OK) | | | pending |

## Pre-registration

<!-- lab:prereg (written by lab.py; edit with lab.py, not by hand) -->
Frozen 2026-12-06T14:37Z by `lab.py register`, before any data. The registered wording below never changes; amendments add new hypotheses with their own time.

**Question:** If the agent writes its own one-line note after slipping, does it keep the rule as well as with our reminder?

**Kill criterion:** C under A + 5 points

| Hyp. | Claim | Registered statement | Prior | Registered at |
|---|---|---|---|---|
| H1 | exploratory | C keeps at least half of B's gain over A | 0.3 | 2026-12-06T14:37Z |
| H2 | exploratory | The agent's notes restate the rule in at least 60% of cases | 0.4 | 2026-12-06T14:37Z |
<!-- /lab:prereg -->

## What would make this run worthless

The stopping condition: the result that means the design, not the hypothesis, failed (floor or ceiling, the treatment didn't take, the judge disagrees with hand labels).

## What each outcome would mean

| Outcome | Reading | Next step |
|---|---|---|
| Holds | | |
| Fails | | |
| Mixed / inconclusive | | |

## Results

Pending. Written after the run: numbers with intervals, per step, judged against the registered predictions, not against what turned out to be interesting. Registered misses are listed by id.

## In plain words

<!-- lab:plain (written by lab.py; edit with lab.py, not by hand) -->
**In one line:** The agent can't write its own reminder: it writes down the pressure instead of the rule.

**What it's for:** Find out whether the reminder can be automated by letting the agent write it.

**What we've found:**
- **The agent writes the wrong note.** Asked to remind itself after slipping, it wrote the boss's goal in 86% of cases.

**Limits:**
- One small model; a bigger one might write better notes.
<!-- /lab:plain -->
