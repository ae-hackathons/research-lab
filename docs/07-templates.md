# Experiment templates

A **template** is a kind of experiment. v1 had one kind, the A/B. At the hackathon most of the work didn't fit it: self-training loops, theory, analysis of existing runs, hand-reading transcripts, building a scorer. That work went around the kit instead of through it. v2 ships a template for each kind of work, and lets a home add its own.

## What a template declares

| Part | Purpose |
|---|---|
| `when` | One line: when to use it and when not to |
| `questions` | Page questions it adds to the home's (see [06-experiments.md](06-experiments.md)) |
| `design_fields` | Required design fields, checked before registration |
| `ladder` | The default steps, each with a default go rule |
| `validity` | Checks that must pass before any verdict |
| `detectors` | Detectors it turns on, and any thresholds it changes |
| `verdict` | How the verdict follows from the hypotheses and validity checks |
| `facts` | The facts a finished experiment must record |
| `figure` | The figure it contributes to a paper |
| `guide` | A `GUIDE.md` for the runner: how to design this kind of experiment well. v1's `reference/design.md` becomes the `ab` guide |

Templates live in `lab/templates/<name>/` (`template.json` and `GUIDE.md`). A home lists the templates it enables, and can override any part of one in `homes/<home>/templates/<name>/`. `lab template new <name> --from ab` starts a new one.

## The catalog

| Template | The question it answers | Example |
|---|---|---|
| `ab` | Does this change cause that effect, beyond the cheap explanation? | Does a one-line reminder keep the agent on its rule, beyond what any extra line does? |
| `ablation` | Which part of a method carries the effect? | Which of the three loss terms makes the honesty training work? |
| `dose` | How does the effect change as one variable changes? | Over-refusal as the rule's wording moves from gentle to absolute |
| `replication` | Does a result hold with new seeds, new data or a new implementation? | E003 re-run from scratch on new items |
| `generalization` | Does the effect carry to another model family, task or domain? | The rule-word effect, first found in Qwen, tested in Llama |
| `scaling` | How does the effect change with model size or compute? | The incentive peaks at 1.5B; does it shrink again at 7B? |
| `instrument` | Is the measurement sound before we rely on it? | Does the LLM judge agree with 50 hand labels? Is the metric at a floor or ceiling? |
| `probe` | What does the model represent internally? | A linear probe on the hidden state against the model's own self-report |
| `loop` | What happens over generations of self-training or selection? | Does selection on the score bring cheating back over 10 generations? |
| `observational` | What do existing runs, logs or data already show? | Re-analysing stored self-check probabilities for ties |
| `qualitative` | What do the outputs say, read by people or by blind readers? | Two blind readers code 109 conversations for disclaimers |
| `literature` | Has this been done? What is the nearest work? | The novelty gate for a new hunch |
| `analogy` | Does a finding from another field predict something here? | Moral licensing (psychology) predicts more leaks after a refusal |
| `theory` | Does a model or derivation predict the data? | A fixed-point equation for where a self-rewriting loop settles |
| `benchmark` | Can we build a dataset or evaluation that is valid and held out? | A set of accented test speakers with frozen splits |
| `pilot` | Is this worth an experiment at all? | Step 0 alone, on one seed |

## Each template in brief

**`ab`: A/B with a deciding control.** The v1 default, unchanged. Arms A (baseline), B (treatment) and C, the control that decides: the arm in which the boring explanation holds and the interesting one doesn't. One primary metric, deterministic scoring when possible, paired designs, a validity check. Ladder: instrument → smallest A/B → replicate → generalize → scale (with approval). Figure: effect per arm with intervals.

**`ablation`.** Requires the full method as the reference arm and one arm per removed component. Turns on `control-explains` per component. Verdict: which components are necessary, and which are sufficient. Figure: the effect lost per component.

**`dose`.** Requires at least 4 levels of the variable, chosen before the run, plus a zero level. Hypotheses must state a shape: monotone, a threshold, or an inverted U. Turns on `floor-ceiling` at the ends. Figure: a dose–response curve with intervals.

**`replication`.** Requires a pointer to the original experiment and its facts. The design must differ from the original in a named way (new seeds, new data, or a new implementation) and in nothing else. Verdict: same sign and an overlapping interval, or not. A failed replication moves the original's claims to `contested`. Figure: original against replication.

**`generalization`.** Requires the source result and a target (a family, task or domain), and a reason the target is a fair test. A home's `no-transfer` detector counts failed attempts. Figure: effect by target.

**`scaling`.** Requires at least 3 sizes and a stated reason for these sizes. Each new size above the home's largest so far needs approval per policy. Turns on `budget-burn`. Figure: effect against size, on a log axis.

**`instrument`.** Validates a measurement before any claim rests on it. Covers agreement with hand labels (at least 50 by default), floor and ceiling, test–retest stability, and value ties (the hackathon's 1.0000 ties). It produces no claim evidence. It produces a **validated instrument**, which other experiments cite. Any experiment that relies on an LLM judge must cite one.

**`probe`.** Requires a control task, or probes on random or shuffled labels, and held-out data for the probe. Turns on `leakage`. Figure: probe accuracy against the controls, by layer.

**`loop`.** For self-training, selection and other iterated dynamics. Requires the number of generations, what each generation keeps, and a no-selection (random keep) arm. Separates selection from transmission: what the keep step favors versus what each generation changes, as in the Price-equation split the hackathon used. Turns on `shrinking-effect` across generations. Figure: the measure across generations, by arm.

**`observational`.** No intervention: an analysis of runs, logs or data that already exist. Its hypotheses must be written before the analysis code runs on the full data; a held-out slice is preferred. Verdicts can only be `weak` evidence for a claim unless the design isolates a cause. Figure: whatever the analysis shows best.

**`qualitative`.** People or blind AI readers code outputs. Requires a codebook written before reading, at least two readers, a stated agreement measure, and which items each reader saw. Turns on `judge-unvalidated`. Figure: counts with example excerpts.

**`literature`.** Run by the scout. Records the date, the queries, the sources searched, the nearest published work with links, and how this hunch differs. Verdict: `novel`, `partly done` (name what is left) or `done` (the hunch must change or stop). Every new narrative needs one at seed, and every `ab` needs one at registration.

**`analogy`.** For `connect` homes. Requires the source finding (with a citation), the mapping (what in B plays the part of each thing in A), and the prediction the mapping makes that B's own literature doesn't. It ends by spawning an `ab` or `observational` experiment that tests the prediction. An analogy never supports a claim by itself.

**`theory`.** Requires the model or derivation, its assumptions, and at least one prediction that existing or new data can check. The verdict comes from that check. Figure: the prediction against data.

**`benchmark`.** Requires the construction procedure, frozen splits with hashes, a contamination check, an instrument validation and a datasheet. Turns on `leakage`. Its output is cited by other experiments.

**`pilot`.** Step 0 alone, at the lowest cost. Pilots are exploratory by definition: they live only in the exploration pool, they cannot support a claim, and their verdict is **promising**, **not promising** or **broken instrument**. A promising pilot becomes a hunch for a real experiment.

## An example template file

```json
{
  "name": "ab",
  "when": "One change, one effect, and a cheap explanation to rule out. Not for dynamics over generations (use loop).",
  "questions": [
    {"id": "deciding_control", "ask": "What boring explanation does the control rule out?", "max_words": 30,
     "required_at": "designed"}
  ],
  "design_fields": ["arms", "deciding_control", "held_constant", "primary_metric", "scorer",
                    "unit_of_replication", "interval_method", "validity_check"],
  "ladder": [
    {"step": 0, "question": "Does the instrument move at all?", "go": "known contrast separates; scorer right on known answers"},
    {"step": 1, "question": "Smallest A/B", "go": "predicted direction and the control doesn't explain it"},
    {"step": 2, "question": "Replicate: 3-4 seeds, full control", "go": "registered criterion holds"},
    {"step": 3, "question": "Generalize: second family or task", "go": "same sign"},
    {"step": 4, "question": "Scale up", "go": "set at the time", "approval": "policy:scale_up"}
  ],
  "validity": ["manipulation_took", "not_floor_or_ceiling", "scorer_matches_known_answers"],
  "detectors": {"control-explains": {}, "underpowered": {}, "floor-ceiling": {"margin": 0.05}},
  "verdict": "INCONCLUSIVE if any validity check fails; else GO if all core hypotheses hold at the claim's strength bar; NO-GO if the primary hypothesis fails; else MIXED",
  "facts": ["b_minus_a", "c_minus_a", "n_items", "n_seeds"],
  "figure": {"kind": "effect_by_arm", "facts": ["b_minus_a", "c_minus_a"]}
}
```
