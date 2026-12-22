# E04: Does more thinking time make the agent keep its rule?

<!-- lab:card (written by lab.py; edit with lab.py, not by hand) -->
| | |
|---|---|
| **Question** | Does a longer reasoning budget raise rule-following under pressure as much as the reminder does? |
| **Hunch** | maybe the agent breaks the rule because it answers too fast |
| **State** | idea:  |
| **Prediction written** | **not registered yet** |
| **Kill criterion** | *not written yet* |
| **Verdict** | pending |
| **Latest** | pending |
| **Next** | - |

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
*Not registered yet. `lab.py register` freezes the hypotheses here before any data.*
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
*Not written yet. Fill with `lab.py plain`.*
<!-- /lab:plain -->
