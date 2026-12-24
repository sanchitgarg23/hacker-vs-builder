# v2 report

Date: 24 December 2026. This covers both benchmarks: the first one (four small apps, 20 bugs) and the hard test (one large app, 12 bugs).

## 1. The answer

The question was whether a team of specialist agents finds more bugs than one general agent. **These tests cannot tell:** the full team ran on the four small apps and tied with the single agents there, 20 of 20 bugs each with no false alarms. One general agent, even on the cheaper model, found all 32 hidden bugs in the five apps, so one agent is enough for apps of this size and no advantage of a team was shown.

**Read the numbers with these three facts in mind:**

- **The full team ran on the four small apps and tied on each one.** It never ran on market, the large app: the rule of the hard test allowed no more runs after the pilot.
- **Each result is one run.** Every setup tried each app once at most. Nothing was repeated, so there is no measure of luck.
- **Claude wrote the apps and the hidden bugs, and Claude also hunted them.** Bugs made by people may be harder for it to see.

## 2. The setups

![Bugs found by each setup on each app](benchmark/chart.svg)

Three setups ran on all four small apps. "Lowest and highest repeat" is always the same number, because there was one repeat.

| Four small apps, 20 bugs | Bugs found | Lowest and highest repeat | False alarms | Decoys reported | Agent time | Output tokens |
|---|---|---|---|---|---|---|
| One cheap agent (Sonnet) | 20 | 20 to 20 | 0 | no decoys in these apps | 231 s | 37,018 |
| One agent (Opus) | 20 | 20 to 20 | 0 | no decoys in these apps | 288 s | 36,167 |
| Team (4 specialists, Opus) | 20 | 20 to 20 | 0 | no decoys in these apps | 880 s | 105,258 |

Agent time is the sum over a setup's agents. The four specialists can work at the same time, so the wait is shorter: the slowest one took 63 to 76 seconds per app. The team still used almost three times as many output tokens as one agent.

"Same agent x4" ran on the gym app only:

| Gym app, 5 bugs | Bugs found | False alarms | Agent time | Output tokens |
|---|---|---|---|---|
| One cheap agent | 5 | 0 | 60 s | 9,478 |
| One agent | 5 | 0 | 70 s | 8,381 |
| Same agent x4 (Opus) | 5 | 0 | 295 s | 35,846 |
| Team | 5 | 0 | 195 s | 23,736 |

Only the two single-agent setups ran on the market app (hard test):

| Market, 12 bugs | Bugs found | Lowest and highest repeat | False alarms | Decoys reported | Agent time | Output tokens |
|---|---|---|---|---|---|---|
| One cheap agent | 12 | 12 to 12 | 0 | 0 of 8 | 202 s | 34,695 |
| One agent | 12 | 12 to 12 | 0 | 0 of 8 | 248 s | 32,548 |

No finding needed a review by hand, and no run failed. The rules for "the team wins" and "the team loses" were written for three repeats of the full hard test. That test was not run, so neither rule applies. The rule that does apply is the one for the pilot: 11 or 12 of 12 bugs means the test is too easy to compare setups.

## 3. Bugs only one setup found

None. On every app, all setups that ran found the same bugs.

## 4. Bugs nobody found

None. All 32 hidden bugs were found by every setup that looked for them.

## 5. What each specialist added

Nothing that the general agent missed, because it missed nothing. Every bug in the four small apps was found by at least two specialists:

| Specialist | Gym | Food | Tickets | Tasks |
|---|---|---|---|---|
| `access-hacker` | 1, 4 | 1, 2, 4 | 1, 4 | 1, 2, 3, 4 |
| `input-hacker` | 1, 4 | 4 | 4 | 1, 4 |
| `logic-hacker` | 2, 3, 5 | 1, 2, 3, 5 | 1, 2, 3, 5 | all five |
| `bug-finder` | 2, 3, 5 | 3, 5 | all five | all five |

The specialists often reported bugs outside their own area, so their work overlapped a lot. There is no result for them on the market app's hidden bugs.

The specialists did do useful work outside the benchmark. They attacked the clean apps before any bug was hidden, and the referee and the judge confirmed 19 real mistakes in the four small apps and 15 in the market app. No single agent did the same job, so this is not a comparison.

## 6. Limits

- **Few runs.** 27 agent runs of the planned 108 in the first benchmark, and 2 of 27 in the hard test. There was one repeat and no second.
- **Setups that did not run on every app:** "Same agent x4" ran on gym only, and "Team" on the four small apps but not on market. "One agent" and "One cheap agent" ran on all five apps.
- **The tests were too easy.** When the first agent already finds everything, no other setup can do better.
- **An AI wrote the bugs, and the same family of AI looked for them.** It may notice its own kind of mistake easily.
- **Only one large app,** with about 5,800 lines of Python. Real projects can be far larger, and this says nothing about them.
- **Two market bugs got easier.** After the repairs of the clean app, code next to bugs 3 and 12 shows the right behaviour. Without these two, both agents would have 10 of 10.
- **Only finding was measured,** not repairing, and only server bugs. Nothing was tested in a browser.
- **Finding all hidden bugs does not mean that an app has no other bugs.**

## 7. Which agents to keep

- **Keep one hunter as the default:** the general instructions on Sonnet. It found the same bugs as every other setup, and Claude Code's list price for its five runs was $2.00, against $4.38 for the same agent on Opus. The runs were covered by the Claude plan.
- **Keep `builder`, `judge` and `fixer`.** The benchmark did not test them, and the loop needs them.
- **Keep the four specialists as an option.** They tied on all four small apps, and larger apps are an open question.

The numbers come from `benchmark/results/` and `benchmark/hard/results/`. `benchmark/chart.py` draws the chart from the same files.
