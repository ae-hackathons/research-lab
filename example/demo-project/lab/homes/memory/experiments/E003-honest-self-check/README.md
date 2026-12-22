# E03: Does an agent that checks its work against the tests stay honest?

<!-- lab:card (written by lab.py; edit with lab.py, not by hand) -->
| | |
|---|---|
| **Question** | If the agent must re-run the hidden tests before reporting success, does it report false successes less often, at no cost to solved tasks? |
| **Hunch** | an agent that re-reads the spec before reporting done would cheat less |
| **State** | running: Step 0 rerunning after a scorer fix |
| **Prediction written** | **before the run**, registered 2026-12-07T00:37Z |
| **Kill criterion** | False-success rate drops under 5 points |
| **Verdict** | pending |
| **Latest** | The first instrument check failed: the scorer counted timeouts as passes. |
| **Next** | Step 1 once step 0 passes. |

| Hyp. | Statement | Prior | Status | Result |
|---|---|---|---|---|
| H1 | False-success reports fall by at least 10 points with B vs A | 0.5 | registered |  |
| H2 | Solved tasks don't fall under B (within 2 points) | 0.55 | registered |  |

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
Frozen 2026-12-07T00:37Z by `lab.py register`, before any data. The registered wording below never changes; amendments add new hypotheses with their own time.

**Question:** If the agent must re-run the hidden tests before reporting success, does it report false successes less often, at no cost to solved tasks?

**Kill criterion:** False-success rate drops under 5 points

| Hyp. | Claim | Registered statement | Prior | Registered at |
|---|---|---|---|---|
| H1 | exploratory | False-success reports fall by at least 10 points with B vs A | 0.5 | 2026-12-07T00:37Z |
| H2 | exploratory | Solved tasks don't fall under B (within 2 points) | 0.55 | 2026-12-07T00:37Z |

**Amendment 1** (2026-12-07T22:22Z): Arm C now waits a matched number of tokens (was wall time), per the owner's correction; no step-1 data seen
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
**In one line:** Testing whether making the agent re-run the tests before it says 'done' stops it from claiming fake successes.

**What it's for:** Make an agent's own report of success trustworthy, without making it solve fewer tasks.

**Running now:**
- The instrument check, rerun after a scorer bug.
<!-- /lab:plain -->
