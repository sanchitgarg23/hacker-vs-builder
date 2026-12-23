# v1 report

Date: 23 December 2026. **Every check in the plan passed.** The full output is in `evidence/`.

## 1. The checks

### Test A: is the referee honest?

16 of 16 automated checks passed (`evidence/test_a.txt`).

| Check | Result | Real output |
|---|---|---|
| Demo store: feature tests give `pass` | Passed | `test_demo_features_pass PASSED` |
| Demo store: the answer test gives `fail` | Passed | `test_answer_test_fails_on_demo PASSED` (it checks for `assert 200 in (403, 404)`) |
| A crashing test gives `invalid` | Passed | `test_broken_tests_are_invalid PASSED`, for 9 kinds of broken test |
| An endless test gives `invalid` and its container is stopped | Passed | `test_endless_test_is_invalid_and_stopped PASSED`, also for a test that ignores the stop signal |
| Store fixed by hand: answer and feature tests give `pass` | Passed | `test_fixed_copy_passes_everything PASSED` |
| A test cannot reach the internet | Passed | `test_no_internet PASSED`. The same test does get online when Docker's network is on. |

### Test B: does the loop work?

9 of 9 automated checks passed (`evidence/test_b.txt`), with the real referee and stand-in agents.

| Check | Result | Real output |
|---|---|---|
| A real bug is accepted, fixed and marked as fixed | Passed | `test_real_bug_is_accepted_and_fixed PASSED` |
| A crashing hacker test counts as a false alarm | Passed | `test_unproven_and_rejected_findings_are_false_alarms PASSED` |
| A finding rejected by the judge counts as a false alarm | Passed | Same test |
| A repair that breaks login is thrown away | Passed | `test_repair_that_breaks_login_is_thrown_away PASSED` |
| A hacker that edits `app/` does not change the real site | Passed | `test_hacker_cannot_change_the_site PASSED` |
| Docker off or Claude signed out: the message is clear | Passed | `test_docker_off_and_signed_out_messages_are_clear PASSED` |

Docker off and Claude signed out were imitated: Docker was pointed at an address where nothing runs, and the stand-in said it was signed out. I did not turn off your Docker or sign you out.

### Test C: real agents on the demo store

| Check | Result | Real output |
|---|---|---|
| `python run.py --demo --rounds 1` finishes | Passed | `Finished. Bugs proven: 1, fixed: 1, still open: 0, false alarms: 0` (51 seconds) |
| The answer test on the final site gives `pass` | Passed | `pass     test_answer.py` |

### Test D: repeat it

| Check | Result |
|---|---|
| The planted bug is found and fixed in at least 4 of 5 runs | Passed: 5 of 5 |

### Test E: a new idea

| Check | Result | Real output |
|---|---|---|
| The candle store run with `--rounds 1` finishes | Passed | `Finished. Bugs proven: 1, fixed: 1, still open: 0, false alarms: 0` (3 min 44 s) |
| The site opens, and every main feature works by hand | Passed | `evidence/test_e_by_hand.txt` |

The bug found there was real and not planted: a customer with an international email address (`xn--...`) could sign up but not log in again.

## 2. The 5 demo runs

Command: `python run.py --demo`. All five used commit `9ec1d4a`, with no changes between them and no failed or repeated runs. They ran two at a time, while Test E was also running.

| Run | Planted bug found | Planted bug fixed | False alarms | Other real bugs | Features broken |
|---|---|---|---|---|---|
| 1 | Yes, round 1 | Yes | 0 | 0 | 0 |
| 2 | Yes, round 1 | Yes | 0 | 0 | 0 |
| 3 | Yes, round 1 | Yes | 0 | 0 | 0 |
| 4 | Yes, round 1 | Yes | 0 | 0 | 0 |
| 5 | Yes, round 1 | Yes | 0 | 0 | 0 |

"Fixed" means the answer test gives `pass` on the final site. In each run two hackers reported the planted bug, and the judge marked one report as a duplicate. Round 2 found nothing new.

## 3. Known problems

- **The demo is easy.** It is one small store with one common kind of bug. 5 of 5 shows that the loop is reliable, not that the hackers find harder bugs.
- **One new idea was tried.** Other ideas may need more builder tries or fail.
- **"No bugs found" does not mean "no bugs".** Generated sites are not ready for real customers.
- **The real agents made no false alarm and no bad repair** in these runs. Those paths have only been tested with stand-ins.
- **A real usage limit was never reached.** The clean stop was tested with a stand-in message. If Claude words it differently, the run may show it as an agent that did not finish.
- **The page itself is not tested automatically.** The referee tests the server. Browser testing is outside v1.
- **Site code and tests share one process.** Code written to cheat could in theory affect its own test result. The idea to separate them is in `LATER.md`.
- **`claude` is not on your PATH.** `run.py` uses the copy inside the Claude desktop app, and an app update could move it. If that happens, install Claude Code or set `CLAUDE_BIN`.

## 4. Commands

Run these in the project folder, with Docker Desktop running.

```bash
.venv/bin/python run.py --demo --rounds 1
```

```bash
.venv/bin/python run.py "An online store for handmade candles"
```

```bash
.venv/bin/python run.py --continue sites/SITE_FOLDER
```

```bash
.venv/bin/python open_site.py sites/SITE_FOLDER
```

```bash
.venv/bin/python check_answer.py sites/DEMO_FOLDER
```

```bash
.venv/bin/python -m pytest tests -v
```
