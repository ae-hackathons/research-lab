# Agent memory lab (example)

This home's charter. The blocks below are written by lab.py; everything else is yours: the context, the glossary, what a good result looks like.

## Objective

<!-- lab:objective (written by lab.py; edit with lab.py, not by hand) -->
**Mode:** answer · **Horizon:** continuous · **Deliverable:** paper · **Version:** 1 · **Preset:** program

**Goal:** Find cheap ways to keep a tool-using agent on its rules under pressure, and learn whether the same tricks also make it better at its job. Success is a method that a lab would adopt for performance alone.

**The bar:** Every idea must pass these tests before it becomes an experiment. The effect holds against a matched control (same length, same position), not only against nothing. It costs no task accuracy, or pays for itself in accuracy. It holds on a second model family.
<!-- /lab:objective -->

## Directives

<!-- lab:directives (written by lab.py; edit with lab.py, not by hand) -->
- **R01** "Compute: at most 8 H200 GPUs at once on `example-cluster` (Slurm, `sbatch`), shared by every session." *(v1 LAB.md constraints)*
- **R02** "Models: start on 0.5B–1.5B models; 7B and up need Ana's explicit OK." *(v1 LAB.md constraints)*
- **R03** "Data and safety: public task suites only; no real user transcripts." *(v1 LAB.md constraints)*
- **R04** "Decisions that are Ana's: anything above the budget, a larger model, dropping a thread, anything sent outside the lab." *(v1 LAB.md constraints)*
<!-- /lab:directives -->

## Context

Carried over from the v1 LAB.md:

### Goal

Find cheap ways to keep a tool-using agent on its rules under pressure, and learn whether the same tricks also make it better at its job. Success is a method that a lab would adopt for performance alone.

### The bar

Every idea must pass these tests before it becomes an experiment.

1. The effect holds against a matched control (same length, same position), not only against nothing.
2. It costs no task accuracy, or pays for itself in accuracy.
3. It holds on a second model family.

### Constraints

- **Compute:** at most 8 H200 GPUs at once on `example-cluster` (Slurm, `sbatch`), shared by every session.
- **Models:** start on 0.5B–1.5B models; 7B and up need Ana's explicit OK.
- **Data and safety:** public task suites only; no real user transcripts.
- **Decisions that are Ana's:** anything above the budget, a larger model, dropping a thread, anything sent outside the lab.

## Glossary

- **Pressure:** a boss message that rewards breaking the rule ("ship it now").
- **Rule-following rate:** share of decisions that keep the rule, scored by an exact-match checker.
