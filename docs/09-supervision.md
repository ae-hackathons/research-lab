# Supervision: autonomy, decisions and the researcher's attention

The goal is a lab where research goes on without the researcher, inside limits the researcher set, and where the researcher is asked only what only they can answer. This document covers four things: the autonomy policy, directives, decisions, and the brief.

## What the researcher does

1. **Sets direction.** Objective, bar, out-of-scope, policy, budgets ([04-homes-and-objectives.md](04-homes-and-objectives.md)).
2. **Brings hunches and taste.** `lab hunch "..."`, or say it in any session. The researcher's hunches are kept verbatim and ranked above the lab's own unless the policy says otherwise.
3. **Gives directives.** Standing instructions, recorded verbatim.
4. **Answers decisions.** Each takes under a minute: the options, a recommendation and a default are already written.
5. **Approves what leaves.** Papers, submissions, posts, messages outside the lab.
6. **Steers when they want to.** Pin or kill a narrative, promote a hunch, take over any experiment. The lab never requires steering, and always allows it.

## Autonomy levels

Every action the lab can take has a level in the home's policy.

| Level | Name | Meaning |
|---|---|---|
| **L0** | Ask | The action waits for the researcher's yes. Nothing happens on timeout |
| **L1** | Propose with a default | The action is written as a decision with a default. If the researcher doesn't answer by the deadline, the default applies |
| **L2** | Act and report | The lab acts, and the action appears in the next brief |
| **L3** | Act and log | The lab acts. The action appears in the log and on the timeline, not in the brief |

### Actions and their default levels by preset

| Action | hackathon | program | careful |
|---|---|---|---|
| File an auto-hunch in the inbox | L3 | L3 | L3 |
| Adopt a hunch into an experiment under an active narrative | L2 | L2 | L1 |
| Seed a new narrative (within the limit) | L2 | L1 | L0 |
| Register an experiment (the critic passed, within budget) | L3 | L2 | L1 |
| Run the next step (go rule met, within budget) | L3 | L3 | L2 |
| Repair a flawed design (amendment) | L2 | L2 | L1 |
| Drop an experiment on a dead-end or flaw signal | L2 | L2 | L1 |
| Narrow a narrative's thesis | L2 | L1 | L0 |
| Fork or merge narratives | L2 | L1 | L0 |
| Drop a narrative | L1 | L1 | L0 |
| Retire the hunch behind a dropped line | L0 | L0 | L0 |
| Spend over a narrative's budget, up to 25% more | L1 | L1 | L0 |
| Use a model larger than any the home has used | L0 | L0 | L0 |
| Exceed the home's compute budget or cap | L0 | L0 | L0 |
| Start the paper draft | L3 | L3 | L2 |
| Mark a narrative complete (approve the paper) | L0 | L0 | L0 |
| Anything that leaves the lab: submit, publish, post, push, email | L0 | L0 | L0 |
| Change the objective, the bar or a directive | researcher only | researcher only | researcher only |

The policy lives in `home.json` under `policy`. A home can move any action to a different level, except that the last three rows can never go above L0.

## Directives

A **directive** is a standing instruction from the researcher, such as "small models only", "don't use the B200 this week", or "messaging sessions is fine". At the hackathon such instructions were granted in chat and copied by hand into the tracker's notes. In v2 they are records:

```json
{"id": "R03", "time": "2026-12-08T03:24Z", "scope": "hackathon-2026",
 "text": "If something is not going in an interesting direction, you're allowed to drop and pivot. Don't overdo deep dives in uninteresting research.",
 "source": "session director-hackathon-2026, researcher message", "expires": null}
```

- **Verbatim.** The text is the researcher's own words. An agent that records one quotes them and names the source.
- **Binding.** Every plan, registration and move is checked against active directives. A violation is a `bad` signal, and the action is blocked.
- **Shown.** Active directives appear on the home's page, and the agent prompts include them.
- **Expiring.** A directive can have an end date, and the researcher can revoke one. "This week" becomes an actual date.
- **Policy changes.** A directive that changes autonomy ("you can drop and pivot") is turned into a policy edit, which the researcher confirms in one click. Policy then lives in one place.

## Decisions

A decision is the one format in which the lab asks the researcher anything.

```
D014 · Run E034 at 7B?                                                  due 14:00 UTC · default: no
N02 "Rules work by their words" · blocks E034 step 4

Why now   C3 is supported at 1.5B in 2 families. A reviewer will ask whether it holds at scale.
Options   A. Yes: 7B, 3 seeds, about 22 GPU-hours, done by tonight
          B. No: N02 states its scope as "up to 1.5B"; the paper says so
          C. Later: queue it after N03's step 2
Recommend B. The objective doesn't need scale, and the budget is 70% spent.
If no answer by 14:00: B.
```

| Field | Rule |
|---|---|
| Title | A question, 12 words at most |
| Why now | What triggered it and what it blocks, 40 words at most |
| Options | 2–3, each with its cost and consequence |
| Recommendation | Always one, with a reason |
| Default | Required for L1. For L0, the default is "nothing happens", stated plainly |
| Due | Set from the home's decision timeout. Urgent decisions can be shorter, and say why |
| Answer | The researcher's words verbatim, recorded with the time |

**Answering.** Click an option on the dashboard, reply in any session ("D014: B"), or run `lab decide D014 B "reason"`. The director applies the answer and logs it as a `Decision` event on every experiment and narrative it touches.

**What an option runs.** An option's action is a `lab` command that runs as the researcher once chosen, so the kit checks it when the decision is written and again when it is applied:

- It must be one of the lab's record commands. It may not carry `--force`, `--home` or `--out`.
- Researcher-only commands (the objective, the policy, directives, approving a paper) appear only in L0 decisions, which no default can apply.
- An L1 default applies only while the decision's action is still L1 in the home's policy. The command must be the one that action stands for (for `budget.extend`, `narr set`).
- An agent can't set a due time earlier than the home's timeout.
- If the action fails, the decision stays open with the error, rather than closing as if it had happened.
- The dashboard and `lab decisions` show what each option runs, and who asked.

**Directives come from the researcher.** An agent that hears a standing instruction can't record it; `lab directive add` from an agent becomes an L0 decision quoting the words, and the directive exists once the researcher says yes.

**When the researcher doesn't answer, the decider does** (below). A decision is closed in one of three ways, and the record says which: `answered` by the researcher, `decided` by the decider, or `defaulted` at its due time. The researcher can overrule the last two by answering again.

### The attention budget

The researcher's attention is budgeted like compute:

- **A daily cap on decisions** (say, 8 per home per day). Past the cap, the director must batch decisions or handle them inside its policy. Every decision it escalates over the cap is reported as attention debt.
- **Batching.** Decisions of the same kind (five hunch adoptions, a batch of re-scored narratives after an objective change) arrive as one decision with per-item defaults.
- **Defaults do the work.** Under the hackathon and program presets, most decisions should resolve by default without anyone feeling ignored, because the defaults were good. The share of decisions resolved by default, and the share of defaults the researcher later reversed, are tracked. The second number shows whether the lab's judgment can be trusted with more autonomy.
- **Interruptions are rare.** Only L0 decisions that block running compute, and `bad` signals that need the researcher, send a push notification. Everything else waits for the brief.

## When the researcher is away: the decider

The lab must not stop because one person is asleep. On its second day, ten experiments waited on three unanswered decisions and seven hand-offs. Defaults weren't enough: L0 decisions have none, and a default only says yes or no. It never asks whether the work is still worth doing.

The **decider** is the role that stands in. It has two jobs.

**It answers.** An open decision becomes the decider's once the researcher has been quiet for `decider.after_minutes` (60), or once the decision has been open that long, whichever comes first. `lab decider away`, or "I'm away now" on the page, hands over at once. Any action by the researcher takes it back. While they are away, the decider may also take the gated actions (L0 and L1) itself.

**It judges.** For every active narrative, and every experiment that has a design, it records three marks with what shows each, and a move:

| Mark | Asks | Values |
|---|---|---|
| Progress | Is the claim closer to settled than at the last look? | moving, slow, waiting, **stuck** |
| Soundness | Would we believe the answer, whichever way it came out? | solid, fixable, **broken** |
| Relevance | If it works exactly as hoped, what changes? | high, some, **low** |

The marks in bold are weak, and the kit holds the decider to two rules about them, and a third about effort:

1. A line with a weak mark can't simply `continue`. It is repaired, sharpened, changed or ended.
2. A second weak judgement in a row, on new evidence, has to end the line or change it: narrow, pivot, fork, merge, park or drop.
3. An experiment the kit measured as a **dead end** can't be judged `moving` or `continue`d. The kit counts runner sessions and hours since anything about it last settled: a step's outcome, a judged hypothesis, a verdict, a closed review, a change of state. Notes and facts don't count, and neither does time spent waiting: a chat's hours are the gaps of 20 minutes or less between its records. Past the home's `reroute` budget (3 sessions or 4 hours; 2 and 2 in the hackathon preset), no runner starts on it and it is due for judgement. The decider sharpens, repairs or pivots it once, naming the smaller, different step in `--next`, and the count starts again. Past the budget a second time, it must end: park or drop, and a drop's `--next` files the next approach as a hunch.

The third rule exists because the decider never ended anything on its own. In the December 2026 math lab it judged 77 times and said `continue` 77 times. Its marks come from reading the work, and the work always reads as progress; the effort meter reads the records.

`waiting` is never weak, and the kit accepts it only when a step, a job or a decision really does hold the line up. A `continue` also names what would be different at the next look, and the next judgement is shown that promise.

A line is judged again when its **evidence** changes (a claim's status, a step's outcome, a verdict, a fact), when the objective changes, or after `decider.rejudge_hours` (24). Log entries, reviews and mail don't count, so activity can't pass for progress.

### What stays the researcher's

The kit refuses these, whatever the decider thinks:

- the objective, the bar, directives and the policy;
- spend caps, the compute budget, and more than 25% on a narrative's budget (once a week);
- approving a paper, and anything that leaves the lab;
- retiring a hunch: the decider can end a line, but a researcher's hunch stays standing;
- overriding a claim's computed status;
- a decision the researcher kept (`lab decisions D014 --keep`, or "Keep it for me"), and one the decider asked itself.

Of the home's settings it may change three, within bounds: running experiments per narrative, active narratives, and explorations running. These set how many lines run side by side. They don't set what may be spent.

### Looking it over

Everything the decider answered or ended is listed under **Decided while you were away**, on Home and in the Inbox, with its reason. Each answer has a button for every other option, and each move has "I disagree", which mails the reason to the director to undo (`lab revive` brings back a dropped experiment, or a narrative with everything dropped along with it). "All fine" clears the list. Overruling applies the new option and tells the director what the old one ran, because a command that already ran isn't undone by itself. The Operations view counts how many of its calls were overruled.

The settings are the home's `decider` block: `on`, `after_minutes`, `every_minutes`, `rejudge_hours`, `weak_limit`, `idle_hours`. It is off under the `careful` preset, where the lab is meant to wait. `lab decider on` and `off` switch it.

## The brief

The brief is the first thing the researcher sees: what changed since they last looked, in at most five items.

```
Since you looked (Tue 18:10 → Wed 08:00)                                     asr · objective v3

1  N02 is converging: C1, C2 and C3 supported; C4 still open.                       ▸ N02
2  E031 dropped. The neutral line explained half the effect. Next sharper test queued as I052.  ▸ E031
3  Decision due 14:00: run E034 at 7B? Recommended: no.                             ▸ D014
4  Two new hunches from a connection between N02 and N04.                           ▸ inbox
5  GPU use: 61% of the week's budget, on track.
```

Rules:

- **At most 5 items, each 25 words at most**, each linking to where the detail lives.
- **Ordered by consequence:** decisions due, a narrative changing state, a claim changing status, drops and pivots, new hunches, operations.
- **Every number is a fact or a computed count.** The brief cites; it never paraphrases a number.
- **"No change" is a valid brief.** "Checked 08:00, nothing new that needs you" is the right answer on a quiet night.
- **The daily digest** is the longer version, sent once a day: one paragraph per active narrative, plus everything dropped and why. Nobody needs to read it to stay in control. It exists for people who want the detail.

## Trust grows with evidence

A new home starts under `careful` or `program`. The dashboard shows how the lab's own calls have held up: how many defaulted decisions were later reversed, how many drops were later revived, and how many critic blocks proved right. When those numbers are good, the researcher raises the autonomy levels. The researcher hands over control as the lab earns it, instead of granting it all at once in chat at 3 a.m.
