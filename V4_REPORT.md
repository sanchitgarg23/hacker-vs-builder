# v4 report: the Browser Tester

Date: 24 December 2026. All output below is real and complete in `evidence/v4/`.

## 1. The answer

In one real run, the Browser Tester (Sonnet) found all 3 planted page bugs. The referee proved each one 3 times out of 3, and all 3 were fixed. On the clean copy no finding was rejected, **but the agent did report 2 problems there**, and the judge accepted both as real. So my clean copy was not perfectly clean.

| "Done when" | Result |
|---|---|
| One real run finds, proves and fixes the 3 bugs | Yes, 3 of 3 |
| A clean copy gives no false alarms | Yes by this project's rule: 0 findings were rejected. Not silent: 2 findings were accepted as real mistakes, see part 3 |
| All earlier tests pass | Yes, 73 of 73, plus 28 new ones |

Each result is one run. Claude wrote the store, the bugs and the agent's instructions, and Claude also hunted the bugs.

## 2. The store with 3 page bugs

`python run.py --demo-pages --rounds 1`:

```
[19:23:00] Looking for problems: Browser Tester
[19:24:06] Referee is testing 3 reported problems, one at a time
[19:24:18] Judge is deciding on 3 proven problems
[19:24:33] Fixer is repairing 3 bugs (try 1 of 2)
[19:25:10] Repair kept: 3 of 3 bugs fixed, nothing broken
[19:25:10] Referee is running the feature tests

Finished. Bugs proven: 3, fixed: 3, still open: 0, false alarms: 0
```

| Planted bug | Kind | Found | 3 runs before the fix | Answer test on the fixed site, 3 runs |
|---|---|---|---|---|
| "My orders" shows a total that ignores the quantities | wrong number | yes | fail, fail, fail | pass, pass, pass |
| Placing an order while logged out does nothing and says nothing | missing message | yes | fail, fail, fail | pass, pass, pass |
| On a phone, a placed order runs off the screen | layout | yes | fail, fail, fail | pass, pass, pass |

The score comes from `check_pages.py` and the answer key (`evidence/v4/run_buggy_score.json`). Every finding matched exactly one planted bug: its test fails on the store with 3 bugs, and passes on the clean store and on the store where only that bug is repaired.

The same order on a phone, before and after the repair. The total was $12.00 for 3 mugs, and the line ran off the screen:

| Before | After |
|---|---|
| ![Before: the order runs off the screen and shows $12.00](evidence/v4/phone_before.jpg) | ![After: the order fits and shows $36.00](evidence/v4/phone_after.jpg) |

| Agent | Model | Seconds | Output tokens |
|---|---|---|---|
| Browser Tester | Sonnet | 66 | 5,083 |
| Judge | Opus | 16 | 1,643 |
| Fixer | Opus | 18 | 1,917 |

## 3. The clean copy

`python run.py --demo-pages clean --rounds 1` ended with `Bugs proven: 2, fixed: 2, still open: 0, false alarms: 0`. The two findings:

1. **When the product list cannot be loaded, the page shows an empty store and says nothing.**
2. **When the server answers an order with an error page, the customer reads a raw script error** (`Unexpected token '<' ... is not valid JSON`).

Neither is a planted bug, and neither happens in normal use: the agent caused the failures itself, by blocking requests in the browser. I agree with the judge that a customer on a bad connection would be misled. Somebody stricter could call them unwanted reports on a copy that was meant to be clean.

I did not repair the clean copy and run again until nothing was reported. The rule, written down before the run, was one run each.

## 4. The trial before the real runs

A first run on the plain demo store of v1 checked the machinery with a real agent. It found 4 page mistakes that nobody had planted, and all 4 were proven and fixed:

- A double click on "Place order" orders twice.
- The page shows an old stock count after a refused order.
- Email and password stay in the login form after logging out.
- A long address makes the page too wide for a phone.

I had already repaired three of them in the clean copy, and then I repaired the fourth. After that, the stores and the agent's instructions were frozen (commit 40d6b10).

## 5. How it works

- **The agent uses a real browser.** It has two tools: `use_site` runs its steps on a fresh copy of the site, on a desktop (1280 x 800) or a phone (390 x 844, touch), and shows it pictures. `try_test` runs one of its tests. In the buggy run it made 5 visits and 3 tries, in the clean run 9 visits and 2 tries.
- **The browser is sealed.** Playwright and Chromium run in their own Docker image, without internet, with a read-only disk and with limits.
- **The referee decides, 3 times.** Each test runs in 3 separate containers. Three failed asserts prove a bug. Different results mean `unreliable`, and the finding is rejected.
- **Crashes and time limits prove nothing.** This also holds when a test catches the time limit and turns it into an `assert`, and for Playwright's own `expect()`.
- **After a repair** the bug's test must pass 3 times, and the feature tests, all earlier bug tests and a check that the page opens without script errors must pass too.
- **The answers are hidden.** The agent's folder holds only its instructions and `BROWSER.md`.

## 6. Tests

- 28 new tests (`tests/test_v4_browser.py`): what counts as proof, 3 runs, no internet, sizes, planted bugs, the loop with stand-in agents, and the agent's tools.
- All 73 earlier tests pass. The benchmark, its agents and its results did not change, and both fingerprints still match.

Full output: `evidence/v4/all_tests.txt`.

## 7. Limits

- **One run on one small store with 3 bugs.** This shows that the loop works, not how many page bugs it finds in general.
- **The agent could read the page's source.** It does not get the server's code, but any browser can show the page's source, and it printed it once in each run. All 3 bugs were visible in its visits, so it did see them as a customer would. I cannot say whether it would have found them without the source.
- **A broken button was not planted as a bug of its own.** The closest is the order button that does nothing for logged-out visitors.
- **I wrote the agent's instructions after choosing the bugs.** They name the four kinds of page bugs you asked for. Before any run, I removed two phrases that came too close to the planted ones.
- **No finding was unreliable in the real runs.** That path, like a repair that breaks the page, has only been tested with stand-ins.
- **Chromium only.** Safari and Firefox may behave differently.

## 8. Usage

The trial and both real runs, with everything around them, took the 5-hour limit from 36% to 47%. The weekly limit stayed at 22%.
