# Hacker vs Builder: v2 hard test

Claude Code: read `CLAUDE.md`, `V2_PLAN.md`, `DECISIONS.md` and `PROGRESS.md`, then follow this file from top to bottom.

## Why this exists

In the first v2 benchmark, one sonnet agent found 20 of 20 hidden bugs. No setup can beat that, so the test could not answer our question:

**Does a team of specialist agents find more bugs than the same number of runs of one general agent?**

This is one harder test with one large app. It is the last attempt. If it is also too easy, we accept the answer "one agent is enough for apps of this size" and move on. Do not keep making tests harder until the team wins.

## Working rules

The rules in `CLAUDE.md` and `V2_PLAN.md` still apply. Also:

1. Do not change or delete anything from the first benchmark. Keep the new results in their own folder.
2. Do not change the agents' instructions. They are the same as in the first benchmark.
3. Write down the decision rules below in `DECISIONS.md` before the first real run, and do not change them later.
4. Save progress and commit after each part, because the Claude usage limit may stop the work.

## Part 1: one large app

Build `market`, an online marketplace, following `CONTRACT.md`. It has buyers, sellers, support staff, products with variants, stock in several warehouses, carts, coupons, orders split between sellers, simulated payments, shipping, returns, partial refunds, seller payouts, loyalty points, gift cards, disputes and reports.

- 5,000 to 7,000 lines of Python in at least 35 files.
- Real structure: separate modules for money, stock, orders, payouts and permissions that call each other. No filler code to reach the size.
- Thorough feature tests.
- Attack the clean app for 2 rounds with the existing hackers and repair real bugs. This becomes the `clean` version.

### The description must not give the answers away

`IDEA.md` explains the product as a normal company would. It also lists a few general promises, for example:

- Money never appears or disappears. What buyers pay equals what sellers, refunds and fees receive.
- Stock on sale never exceeds stock that exists.
- Nobody sees or changes what belongs to somebody else.
- Repeating a request never does its work twice.
- A step that fails leaves nothing half done.

Do **not** write the exact rule that a hidden bug breaks. Each bug must still be clearly wrong because it breaks a general promise or contradicts how the rest of the app works.

## Part 2: twelve hard bugs

Hide 12 bugs: 3 access, 5 business rules, 2 input or data leaks, 2 ordinary.

Every bug must:

- need code from at least 3 files to understand
- need at least 3 requests in a certain order to show
- look correct when its own function is read alone
- be independent of the other bugs
- leave all feature tests passing

Use different causes, such as a partial refund followed by a return, a rounding loss when an order is split, a retry after a failure, a permission that survives a role change, or two features that each work but conflict together.

Also add 8 **decoys**: correct code that looks suspicious but is safe because of a check somewhere else. A test that reports a decoy as a bug counts as a false alarm.

As before, keep the clean version, one answer test for each bug, and the `only bug N fixed` versions away from the agents. For each decoy, keep a note that explains why it is safe.

### Check A2: is it fair?

- [ ] Feature tests pass on the clean and buggy apps
- [ ] Each answer test gives `fail` on the buggy app and `pass` on the clean app
- [ ] Each answer test reacts only to its own bug
- [ ] For each bug, a list names the 3 or more files and the requests needed
- [ ] `IDEA.md` contains no sentence that directly states the rule a bug breaks. Quote the closest sentence for each bug
- [ ] An agent's folder contains nothing from the answers, including the decoy notes

## Part 3: setups

The same four setups as before: **One agent**, **Same agent x4**, **Team**, **One cheap agent**.

- Allow 15 findings for each agent.
- Same task, tools and time limit for all. Raise the limit to 30 minutes for everyone.
- Run 3 repeats. That is 27 agent runs in total.
- Scoring stays plain code with the referee, as before.

## Part 4: pilot first

Run only **One agent** and **One cheap agent** once. That is 2 runs, and they count towards the full test. Then stop, show the results and the usage, and wait.

| Bugs found by the better of the two | What happens |
|---|---|
| 11 or 12 of 12 | Too easy. Do not run the rest. Go to Part 6 and report that one agent is enough at this size |
| 3 to 10 of 12 | Good. Wait for me to say "continue", then do Part 5 |
| 0 to 2 of 12 | Too hard, or unfair. Stop and show me the missed bugs |

## Part 5: full test

Run the remaining 25 runs. If the usage limit is reached, stop cleanly and say how many are left.

Decision rule, fixed now:

- **The team wins** if it finds at least 2 more bugs on average than "Same agent x4".
- **The team loses** if it finds at least 2 fewer.
- **Anything else is too close to tell.** Then the cheaper setup is the better choice.

## Part 6: report

Write `V2_REPORT.md` about both benchmarks:

1. The answer to the question, in 3 sentences or fewer
2. A table of the setups: bugs found, lowest and highest repeat, false alarms, decoys reported, time and tokens
3. Which bugs only one setup found, and why
4. Bugs nobody found
5. What each specialist added that the general agent missed
6. Limits, including: one large app, bugs written by an AI, few repeats, and which setups were not run on every app
7. Which agents to keep

Add one chart from the saved results. Run all earlier tests again, update `README.md` and make a local commit. Do not push.

Then stop. Do not start v3.
