# Progress

v1 is finished (`V1_REPORT.md`). v2 follows `V2_PLAN.md`:

- [x] Part 1: four apps written, with pages and feature tests
- [x] Part 1: v1's agents attacked the clean apps for 2 rounds; repairs are in the clean versions
- [x] Part 2: 20 hidden bugs; Check A passed 13/13 (`evidence/v2/check_a.txt`)
- [x] Parts 3 to 5: `general-hunter`, `benchmark.py`; Check B passed 11/11 (`evidence/v2/check_b.txt`)
- [x] v1's Tests A and B still pass, 16/16 and 9/9 (`evidence/v2/v1_tests.txt`)
- [x] Part 6, steps 1 to 3: frozen in commit 56c9877; small test done, 9 of 108 runs (`evidence/v2/small_test.txt`)
- [ ] Part 6, step 5: everything else
- [ ] Part 7: `V2_REPORT.md`, chart, v1's tests again

## Small test, 2026-12-24

- 9 runs, 0 failures, 5 minutes. 69,060 output tokens. The 5-hour limit went from 74% to 87%, the weekly limit from 8% to 9%.
- Estimate for the other 99 runs: about 150% of one 5-hour limit (so at least two windows), roughly 13% to 15% of the weekly limit, about 1 hour of running time.
- Every setup found all 5 bugs, with 0 false alarms. If the other apps give the same result, the benchmark is too easy to show a difference.

## Two setups on the other three apps, 2026-12-24

- The user asked for "One agent" and "One cheap agent" on food, tickets and tasks, repeat 1: 6 runs, 0 failures (`evidence/v2/two_setups_repeat_1.txt`). They count towards the full benchmark: 15 of 108 runs are done.
- Both found 15 of 15 bugs, with 0 false alarms and nothing for review. No bug was missed. With the gym app, both have 20 of 20 in repeat 1.
- So these bugs cannot show that a team is better: one run of one agent already reaches the maximum.

**STOPPED. Nothing else runs, and the hidden bugs stay as they are, until the user decides.**

# v2 hard test (`V2_HARD_PLAN.md`)

- [x] Decision rules written into `DECISIONS.md`
- [x] Part 1: `market` written (5,743 lines of Python in 70 files), page tried by hand, 53 feature tests pass. It is in `benchmark/hard/answers/market/clean`.
- [x] Part 1: v1's agents attacked the clean app for 2 rounds and proved 15 real mistakes of mine; all are repaired in the clean version (`evidence/v2_hard/clean_market.txt`). None was one of the 12 hidden bugs.
- [x] Part 2: 12 bugs, 8 decoys; Check A2 passed 19/19 (`evidence/v2_hard/check_a2.txt`)
- [x] Part 3: `benchmark.py --hard`; dry run with stand-ins works. The earlier tests still pass: 16, 9, 13 and 12.
- [ ] Part 4: pilot with 2 runs, then STOP:
  `.venv/bin/python benchmark.py --hard --repeats 1 --setups "One agent,One cheap agent"`
