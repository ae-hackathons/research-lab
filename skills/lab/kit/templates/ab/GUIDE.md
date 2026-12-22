# Designing the A/B

The `ab` template's guide (v1's design reference, kept). The aim of a design is to make it hard for a result to be wrong without anyone noticing.

## Arms

- **A, the baseline:** what happens without the intervention, everything else identical.
- **B, the treatment:** the one change the hunch says matters. If the change bundles several things (a longer prompt *and* a new instruction), B tests the bundle, so say so.
- **C, the control that decides:** the arm that separates the interesting reading from the cheap one. Ask: *if B beats A, what boring explanation would also predict that?* Then build an arm where the boring explanation holds and the interesting one doesn't:
  - extra text or position → a neutral line of the same length in the same place;
  - training on any labels → the same examples with shuffled labels;
  - more compute or tokens → a matched budget spent on nothing;
  - a judge that prefers its own style → a judge from another family, or exact-match scoring;
  - selection on the metric itself → a random selection of the same size.
- **Upper bound (optional):** the oracle arm (gold labels, the true answer), to show how much room there is.

Hold constant whatever the arms don't vary, and write it down: items, order, seeds, decoding settings, model version, scorer.

## Metric and instrument

- **One primary metric**, defined so that two people would compute the same number: unit, aggregation, and what counts as a success. Everything else is secondary, and says so.
- **Prefer deterministic scoring:** exact match, unit tests, logprob forced choice with options permuted. When an LLM judge is unavoidable, check it against at least 50 hand labels first and report the agreement.
- **The validity check** is a condition that must pass before any verdict:
  - the treatment took (a manipulation check);
  - the instrument is at neither floor nor ceiling;
  - the scorer agrees with known answers.

  If the validity check fails, the verdict is INCONCLUSIVE, whatever the numbers say.

## Hypotheses

- Each has a direction, a size and a criterion: "B − A ≥ +0.05 on the primary metric, 95% CI above 0, same sign in 3 of 3 seeds".
- **Prior:** the probability, written now, that it holds. Use the whole range. A pile of 0.5s says nothing. A 0.8 that fails is news, and so is a 0.2 that holds.
- 1–4 per experiment. More than that, and the experiment is several experiments.
- **Kill criterion:** the result that drops the direction (not only this design), written before running.

## Seeds and intervals

- **Unit of replication:** what varies between seeds (sampling, data order, initialization). Items and seeds are both sources of variance, so bootstrap over items within a seed, and report the spread across seeds.
- **Default:** 1 seed for a pilot step, then at least 3 (better 4) for any claim. A claim needs the same sign in every seed, or a hierarchical interval that excludes 0.
- **Paired designs** (same items, both arms) are much more sensitive than unpaired ones: use them whenever the arms can see the same items.
- **Several tests:** if the verdict rests on several comparisons, say in advance which one is primary, or correct for the number.

## Baby steps

Each step is the cheapest run that could change our mind, and it runs only after the one before it passed its go rule. Write the go rule for each step before running it.

| Step | Question | Typical cost | Go if |
|---|---|---|---|
| 0 | Does the instrument move at all? A known contrast, a scorer check on known answers, the manipulation check. | minutes, 1 GPU or API | the instrument separates the known contrast; the scorer is right on known answers |
| 1 | Smallest A/B: the smallest model where the effect could show, 1 seed, enough items for a usable interval. | under an hour | the effect is in the predicted direction and the deciding control doesn't explain it |
| 2 | Replicate: 3–4 seeds, the full deciding control, the full item set. | a few GPU-hours | the registered criterion holds |
| 3 | Generalize: a second model family, held-out items or a second task. | a few GPU-hours | the same sign holds |
| 4 | Scale up: a bigger model, only when a question needs it (a trend with size, a capability floor). | needs the owner's OK | |

Spend the budget on seeds and controls at small scale before reaching for size. A step that fails ends the experiment for now: report it, and name what the next, sharper test would be.

## When the result is in

- **Holds or fails** is judged against the registered prediction only. Something interesting that wasn't predicted goes in Results as *exploratory* and becomes a hypothesis for the next experiment.
- **Registered misses** are listed by id in Results, and they stay listed. They are what makes the rest believable.
- **Verdicts:** GO means the bar in LAB.md is cleared, so carry the work forward. NO-GO is a conclusive miss. MIXED means some registered parts held and some failed. INCONCLUSIVE means the validity check failed.
