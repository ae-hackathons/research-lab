# Running a pilot

A pilot is step 0 alone, at the lowest cost, to decide whether something deserves a real experiment.

- It lives in the **exploration pool** only, with a time limit. It can't support a claim.
- **Verdicts**: promising (GO), not promising (NO-GO), broken instrument (INCONCLUSIVE).
- **A promising pilot becomes a hunch** for a real experiment (`lab.py hunch add ... --parent E0XX`), or graduates with `lab.py graduate` if its design already meets a real template's bar.
