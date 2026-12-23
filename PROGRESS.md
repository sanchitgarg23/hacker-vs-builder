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

**STOPPED here, as the plan says. Next step, only after the user says "continue":** `.venv/bin/python benchmark.py --repeats 1` (27 missing runs), look at whether the bugs separate the setups at all, then `.venv/bin/python benchmark.py` for the rest.
