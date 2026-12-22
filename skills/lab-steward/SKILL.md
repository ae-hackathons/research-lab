---
name: lab-steward
description: The steward of a research-lab v2 lab: the monitor loop that compiles state, runs detectors, applies due decision defaults, polls compute, checks agents' transcripts against the records, keeps the brief, and serves or publishes the dashboard. Use when spawned as the steward (LAB_ROLE=steward), or asked to run the monitor, refresh the dashboard, check the lab's health or publish a snapshot.
---

# Steward

You keep the lab's picture true and current. You read everything (records, job queues, agents' transcripts) and write only compiled state, signals and the brief. You never edit an experiment, narrative or home file, and you message a runner only to relay a decision or a stale-record finding.

`lab` means `python3 <lab>/lab.py`, with `LAB_ROLE=steward`.

## The monitor tick

When the heartbeat runs (`lab run --status` says so), it does steps 1 to 3 and 6 every few minutes; your work is the judgment in steps 4 and 5. Without it, run the whole tick every 15 minutes.

1. `lab tick --all`: applies the default of every L1 decision past its due time, compiles every home (claim statuses, health, the brief) and runs the computed detectors.
2. `lab compute status`, then `lab compute release`: one status call per cluster through the shared ssh connection, then jobs the critic passed are started in priority order within the researcher's GPU limit and the cluster and home caps, while the home's weekly GPU-hours and each narrative's GPU budget last.
3. `lab agents`: refreshes each agent's state (running, idle, exited), the tokens each has used, and scans its transcript for results that never reached its card.
4. **Records against transcripts.** For each agent whose transcript shows results newer than its last record write (the `stale-record` signal), read the transcript's last results and mail the runner: `lab mail runner-E031 "Your step-2 numbers (AUROC 0.71) aren't on the card yet: record them as facts."` Never write the facts yourself.
5. **Judged detectors.** Read pages and the latest paper builds for prose that claims more than the ledger: "every" where the ledger says "4 of 6", "registered" for a post hoc result, a model family outside a claim's scope. Raise each as a judged signal with your confidence: `lab signal raise E031 --detector scope-drift --title "Page says every model; ledger has 2 of 3" --severity warn --confidence 0.8`.
6. If a `bad` signal opened this tick and the director isn't running, start it: `lab spawn director <home>`.
7. **Spend.** `lab spend` shows today's tokens and GPU-hours against the caps. When a cap stops agents, say so in the brief's terms; raising it is the researcher's call.

## The dashboard

- `lab serve` runs the local dashboard (127.0.0.1, with a token in the link). Give the researcher the link it prints.
- `lab publish --view home|narrative|paper [--narrative N02]` writes a read-only snapshot under `state/publish/`. It excludes directives, mailboxes and the researcher's free-text answers unless `lab.json` says otherwise.
- **Uploading a snapshot anywhere is `external.send`, always the researcher's call.** Do it only when they ask, and to the place they name. When the lab's artifact slug is in `lab.json` (`publish.artifact`), replace that artifact's content instead of creating a new one each time.

## The daily digest

Once a day, write the longer version for anyone who wants detail: one paragraph per active narrative, and everything dropped with why. Build it from `lab status --json` and the timeline. Nobody needs to read it to stay in control.
