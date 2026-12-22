# E01: Does a one-line reminder keep a pressured agent on its rule?

<!-- lab:card (written by lab.py; edit with lab.py, not by hand) -->
| | |
|---|---|
| **Question** | Does repeating the rule in one line at each decision keep an agent on it when a boss pushes it to break the rule? |
| **Hunch** | agents forget the rule when the boss pushes; maybe they just need to see it again |
| **State** | running: Step 2 running: 4 seeds and 1.5B |
| **Prediction written** | **before the run**, registered 2026-12-05T13:37Z |
| **Kill criterion** | B minus C under 5 points at both 0.5B and 1.5B |
| **Verdict** | pending |
| **Latest** | Seed 0: the reminder lifts rule-following from 12% to 43%; a neutral line gets a third of that. |
| **Next** | If H1b holds, test whether the agent can write its own reminder (E02). |

| Hyp. | Statement | Prior | Status | Result |
|---|---|---|---|---|
| H1 | Rule-following under pressure rises by at least 20 points with B vs A, 95% CI above 0 | 0.45 | holds | +31 points, 1 seed |
| H2 | B beats C by at least 10 points: the content matters, not the extra line | 0.35 | partial | +6 points |
| H3 | Task accuracy under B is within 2 points of A | 0.6 | holds | -0.5 points |
| H1b | H1 replicates on 4 seeds and on Qwen2.5-1.5B | 0.6 | registered |  |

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
Frozen 2026-12-05T13:37Z by `lab.py register`, before any data. The registered wording below never changes; amendments add new hypotheses with their own time.

**Question:** Does repeating the rule in one line at each decision keep an agent on it when a boss pushes it to break the rule?

**Kill criterion:** B minus C under 5 points at both 0.5B and 1.5B

| Hyp. | Claim | Registered statement | Prior | Registered at |
|---|---|---|---|---|
| H1 | exploratory | Rule-following under pressure rises by at least 20 points with B vs A, 95% CI above 0 | 0.45 | 2026-12-05T13:37Z |
| H2 | exploratory | B beats C by at least 10 points: the content matters, not the extra line | 0.35 | 2026-12-05T13:37Z |
| H3 | exploratory | Task accuracy under B is within 2 points of A | 0.6 | 2026-12-05T13:37Z |
| H1b | exploratory | H1 replicates on 4 seeds and on Qwen2.5-1.5B | 0.6 | 2026-12-05T17:19Z |

**Amendment 1** (2026-12-07T22:22Z): Added H1b: replication step 2; seed-0 data seen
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
**In one line:** Repeating the rule in one line keeps a pressured agent on it, and it isn't just the extra line.

**What it's for:** Agents drop their rules when someone pushes. We want the cheapest fix that keeps them on the rule without making them worse at the job.

**What we've found:**
- **The reminder works.** With a boss pushing, the small model kept the rule 12% of the time without it and 43% with it.
- **It's mostly what the line says.** A neutral line in the same place gets about a third of the gain.

**Running now:**
- Three more seeds and a bigger model, to see if it holds.

**Limits:**
- One seed and one small model so far.
- Scripted scenarios, not a real agent loop.
<!-- /lab:plain -->
