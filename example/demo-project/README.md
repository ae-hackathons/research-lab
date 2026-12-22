# Example: Agent memory lab

This is a made-up lab. Look at it before you start your own: it shows the record format and the dashboard. Its people, sessions, cluster (`example-cluster`), jobs and results are all invented.

It started as a v1 lab and was moved to v2 with `lab.py migrate`. The two narratives then got their theses, claims and kills, and each hypothesis was attached to a claim.

Run commands from this folder:

```bash
python3 lab/lab.py brief            # what needs you, five lines at most
python3 lab/lab.py serve            # the dashboard, on 127.0.0.1
python3 lab/lab.py show E001        # one experiment's record
```

## What to look at

| Path | What it shows |
|---|---|
| `lab/homes/memory/home.json`, `HOME.md` | The home's objective, its bar, and the researcher's directives (R01–R04) |
| `lab/homes/memory/narratives/N01-memory/` | An active narrative: a thesis, two core claims and a supporting one, a kill |
| `lab/homes/memory/narratives/N02-self-check/` | A second narrative whose claims are still being tested |
| `lab/homes/memory/experiments/E001-reminder-line/` | A running experiment with registered hypotheses, results, and an amendment (H1b) |
| `lab/homes/memory/experiments/E002-self-written-note/` | A finished one: a NO-GO verdict that counts as evidence *for* N01.C3 |
| `lab/homes/memory/experiments/E003-honest-self-check/` | A failed instrument check: the scorer counted timeouts as passes |
| `lab/homes/memory/experiments/E004-reflection-budget/` | An idea that isn't designed yet |
| `lab/homes/memory/KNOWLEDGE.md` | What the lab has learned so far |
| `lab/state/memory/compiled.json` | What the dashboard reads; `lab.py compile` rebuilds it |

## Why the claims are still weak

The v1 results were judged before v2 existed. They carry no seed counts, no model families and no recorded validity checks, so the strength bar counts them only as weak evidence (`lab.py page N01` lists what each one is short of). For N01.C1 to count as supported, E001 needs its 3-seed step, its validity checks recorded as passed, and the hypothesis judged again with `--seeds 3 --families qwen2.5`.

`lab/lab.py` runs the kit in this repository (`skills/lab/kit`), so the demo always matches the code. A lab made with `lab.py init` gets its own pinned copy of the kit instead.

No run in this folder can reach `example-cluster`. The lab says so and keeps the made-up jobs.
