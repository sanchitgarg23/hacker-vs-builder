# Hacker vs Builder: v2 plan

Claude Code: v1 is finished. Read `CLAUDE.md`, `V1_REPORT.md` and `DECISIONS.md`, then build v2 by following this file from top to bottom.

## The question v2 must answer

**Does a team of specialist agents find more bugs than one general agent?**

In v1's blind test, the bug finder found all 3 hidden bugs by itself. So the answer may be no. Any honest answer is a success. Do not tune anything to make the team win.

## Working rules

The rules in `CLAUDE.md` still apply. Also:

1. Keep v1 working. Its tests must still pass at the end.
2. Ignore `sites/blind-a`, `sites/blind-b` and `sites/blind-c`. Do not copy ideas from them.
3. Never put hints about hidden bugs in app code, file names, commit messages or agent prompts.
4. Freeze the agent instructions before the first real benchmark run. If they change later, throw the results away and run everything again.
5. Never fill in a result for a run that did not happen.

## Not in v2

No fixing during the benchmark, no new kinds of hacker, no browser testing, no payments, no uploads. Put other ideas in `LATER.md`.

## Part 1: four bigger apps

Build these in `benchmark/apps/`. All follow `CONTRACT.md`.

| App | Main features |
|---|---|
| Gym booking | Classes, places, waiting list, memberships, cancellations |
| Food ordering | Restaurants, menus, coupons, order status, three roles |
| Event tickets | Events, ticket types, limits, transfers, refunds |
| Team tasks | Teams, invitations, roles, tasks, comments |

- Each app has 800 to 1,500 lines of Python in several files, not one big `main.py`.
- First build a clean version of each app with thorough feature tests. Attack it with v1's hackers for up to 2 rounds, and repair real bugs. This is the `clean` version.

## Part 2: twenty hidden bugs

Hide 5 bugs in each app.

- Over all 20: 6 access, 6 business rules, 4 input or data leaks, 4 ordinary bugs.
- Over all 20: 5 easy, 9 medium, 6 hard.
- At least 8 need code from two or more files to understand.
- They must look like mistakes a real developer could make.
- They must be independent: repairing one must not repair or hide another.
- The feature tests must still pass with all 5 bugs in place.

For each app, keep these in `benchmark/answers/`, where agents can never see them:

- the `clean` version
- one answer test for each bug
- five `only bug N fixed` versions, used for scoring
- a list with each bug's type, difficulty, cause and files

### Check A: are the hidden bugs fair?

- [ ] Feature tests pass on the clean app and on the buggy app
- [ ] Each answer test gives `fail` on the buggy app and `pass` on the clean app
- [ ] Each answer test gives `pass` when only its own bug is fixed, and `fail` when only another bug is fixed
- [ ] An agent's folder contains nothing from `benchmark/answers/`

## Part 3: the comparison

Create a `general-hunter` agent. Its instructions cover all four areas in about the same detail as the specialists' instructions. Compare:

| Setup | What runs |
|---|---|
| **One agent** | `general-hunter` once |
| **Same agent x4** | `general-hunter` 4 separate times, results combined |
| **Team** | The 4 specialists from v1 once each, results combined |
| **One cheap agent** | `general-hunter` once, on sonnet |

"Same agent x4" matters most. It gives one agent as many attempts as the team, so it shows whether specialists help or whether more attempts help.

To keep it fair:

- Every setup except the cheap one uses opus for all agents, including the bug finder.
- All agents get the same task prompt, tools and time limit.
- Allow 10 findings for each agent. The v1 limit of 4 would stop one agent from reporting all 5 bugs.
- Run everything 3 times. "One agent" may use the first of the four "x4" runs, so it needs no extra runs.

This needs about 108 agent runs: 9 for each app, 4 apps, 3 repeats.

## Part 4: scoring

Scoring is plain code, using the referee. No AI decides the score.

- **Found bug N:** the finding's test gives `fail` on the buggy app and `pass` when only bug N is fixed.
- **False alarm:** the test gives `pass` or `invalid` on the buggy app.
- **Needs review:** the test also gives `fail` on the clean app. It may be a real bug that nobody planted or a bad test. List it separately and explain it. Do not count it for or against any setup.
- Count the same bug once for each setup and repeat.

Record bugs found, false alarms, items for review, seconds and output tokens. Break the bugs down by type and difficulty.

## Part 5: the command

```
python benchmark.py --dry-run
python benchmark.py
python benchmark.py --report
```

- Save every agent run as soon as it ends. Running the command again continues with the missing runs only.
- If the Claude usage limit is reached, stop cleanly and say how many runs are left.
- Record failed runs. Repeat a run only if the failure was technical, and note it.
- `--dry-run` uses stand-in agents and no Claude usage.

### Check B: does the benchmark work? (stand-in agents)

- [ ] A stand-in that reports 3 known bugs scores exactly 3
- [ ] A duplicate counts once
- [ ] A broken test counts as a false alarm
- [ ] Stopping halfway and starting again repeats nothing
- [ ] A usage limit stops cleanly

## Part 6: run it

1. Pass checks A and B.
2. Freeze and commit the agent instructions.
3. Run one app with one repeat. Tell me how much Claude usage it took and estimate the rest.
4. **Stop here and wait for me to say "continue".**
5. Run everything else.

## Part 7: report

Write `V2_REPORT.md` with:

1. A plain answer to the question at the top, in 3 sentences or fewer
2. A table of all four setups: average bugs found of 20, lowest and highest repeat, false alarms, time and tokens
3. Results by type and difficulty
4. Bugs that no setup found, and why
5. Whether each specialist found anything the general agent missed
6. Limits. With 20 bugs and 3 repeats, call a small difference "too close to tell"
7. Which agents to keep for v3

Add one chart of bugs found by each setup, made from the saved results. Update `README.md`, run the v1 tests again and make a local commit. Do not push.

Then stop. Do not start v3.
