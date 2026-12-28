# Progress

v1 is finished (`V1_REPORT.md`). v2 follows `V2_PLAN.md`:

- [x] Part 1: four apps written, with pages and feature tests
- [x] Part 1: v1's agents attacked the clean apps for 2 rounds; repairs are in the clean versions
- [x] Part 2: 20 hidden bugs; Check A passed 13/13 (`evidence/v2/check_a.txt`)
- [x] Parts 3 to 5: `general-hunter`, `benchmark.py`; Check B passed 11/11 (`evidence/v2/check_b.txt`)
- [x] v1's Tests A and B still pass, 16/16 and 9/9 (`evidence/v2/v1_tests.txt`)
- [x] Part 6, steps 1 to 3: frozen in commit 56c9877; small test done, 9 of 108 runs (`evidence/v2/small_test.txt`)
- Part 6, step 5 (the other runs): not done, by the user's decision
- [x] Part 7: replaced by the joint report of the hard test, `V2_REPORT.md`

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
- [x] Part 4: pilot, 2 runs, 0 failures (`evidence/v2_hard/pilot.txt`)
- [x] Part 6: `V2_REPORT.md` and `benchmark/chart.svg`; no more benchmark runs

## Pilot, 2026-12-24

- "One agent" and "One cheap agent" both found 12 of 12 bugs. Each reported exactly 12 problems: 0 false alarms, 0 decoys reported, 0 for review. 248 and 202 seconds, 32,548 and 34,695 output tokens.
- The 5-hour limit went from 57% to 67% and the weekly limit from 15% to 16%, scoring and my own checks around it included.
- Because the result is perfect, I looked for a leak and found none: the tests are in the agents' own words, and an extra agent with the same settings (one short Haiku call, not a benchmark run) was refused when it tried to read this project.
- Bugs 3 and 12 got easier after the repairs from the attack, because neighbouring code now shows the right behaviour. Even without them, the result would be 10 of 10.
- The rule from the plan for 11 or 12 bugs: too easy, no more runs, and the report says that one agent is enough for apps of this size.

**STOPPED. The other 25 runs are not started and, by the rule, will not be.**

# One hunter by default, 2026-12-24

- [x] `hunter.md` (Sonnet) is the default in `run.py`; the four specialists are behind `--team`
- [x] All tests pass: 16, 13, 13, 12 and 19, so 73 of 73, four of them new (`evidence/v2_hard/final_tests.txt`)
- [x] One real run, `run.py --demo --rounds 1`: planted bug found and fixed, 0 false alarms, 57 seconds (`evidence/v2_hard/one_hunter_demo.txt`)
- [x] README updated

**DONE. `--team` was tested with stand-in agents only since this change. v3 is not started.**

# Ready for GitHub, 2026-12-24

- [x] READMEs moved, links and numbers checked (one was wrong: the Python version)
- [x] Folder path replaced in 19 files of `evidence/`
- [x] All files and the full git history searched for passwords, keys, tokens and private emails
- [x] All tests pass, 73 of 73

# v3 small run: the team on the other small apps, 2026-12-24

- [x] `benchmark.py --apps food,tickets,tasks --repeats 1 --setups "Team"`: 12 runs, 0 failures, 0 left (`evidence/v2/team_other_apps.txt`)
- [x] The team ties: 15 of 15 bugs, 0 false alarms, 0 for review; with gym 20 of 20. 685 seconds of agent time, 81,522 output tokens.
- [x] Chart, `V2_REPORT.md`, `README.md` and `docs/USAGE.md` updated
- Usage, scoring included: the 5-hour limit went from 13% to 35%, the weekly limit from 20% to 21%.
- Not run, on purpose: the team on `market` (rule of the hard test), more repeats, v4.
- [x] Benchmark tests pass after the run, 44 of 44

**DONE. Nothing is pushed and v4 is not started.**

# v4: Browser Tester, 2026-12-24

- [x] README says who found the 34 bugs; MIT licence added
- [x] Browser image, browser referee (`browser.py`), the agent `browser-tester` and its tools (`browser_tool.py`)
- [x] 3 page bugs in `page_store/buggy`, answers in `answer_key/pages/`
- [x] Trial on the plain demo store: 4 real page mistakes found, proven and fixed (`evidence/v4/trial_demo_store.txt`)
- [x] Real run on the buggy store: 3 of 3 found, proven and fixed, 0 false alarms (`evidence/v4/run_buggy.txt`)
- [x] Real run on the clean copy: 0 rejected findings, 2 accepted as real (`evidence/v4/run_clean.txt`). The clean copy was not repaired afterwards.
- [x] All tests pass: 101 of 101, that is 73 earlier and 28 new (`evidence/v4/all_tests.txt`)
- [x] `V4_REPORT.md` written, README and `docs/USAGE.md` updated

**DONE. Nothing is pushed and v5 is not started.**

# v5: uploads and simulated payments, 2026-12-24

- [x] Step 1: `hunter-v5.md` written and committed before any bug was designed
- [x] Step 2: clean print shop written; attacked by the old hunter for one round (`evidence/v5/attack_clean.txt`); 2 real mistakes repaired. Docker had crashed on a full disk and was restarted.
- [x] Step 3: 6 bugs in `print_shop/buggy`, 3 about uploads and 3 about payments. Each answer test reacts only to its own bug, in 14 versions of the shop.
- [x] Step 4: decision rule in `DECISIONS.md`, everything frozen (`evidence/v5/frozen.txt`)
- [x] Step 5: old and new hunter both found 6 of 6 bugs with 0 false alarms on the buggy copy; the new one gave 1 false alarm on the clean copy (`evidence/v5/comparison.txt`). By the rule, the old instructions stay.
- [x] Step 6: full run with the old hunter: 6 of 6 bugs found, proven and fixed, 0 false alarms (`evidence/v5/full_run.txt`)
- [x] All tests pass: 119 of 119, 18 of them new (`evidence/v5/all_tests.txt`)
- [x] `V5_REPORT.md` written, README and `docs/USAGE.md` updated

**DONE. This is the last version. Nothing is pushed.**

# Final version for GitHub, 2026-12-25

- [x] README, Limits: passing tests do not prove that a repair is good
- [x] Backup of the full old history as a git bundle outside this folder, checked by restoring it
- [x] History rewritten: private email and folder path replaced in every commit, quoted commit ids updated
- [x] All files and the whole history searched for private data, passwords, keys and tokens
- [x] All 3 fingerprints match (benchmark, hard test, v5 comparison)
- [x] All tests pass: 119 of 119

**DONE. Nothing is pushed.**

# The page, 2026-12-25

- [x] `studio.py` and `studio.html`: type an idea, follow the run, see each bug with its proof, open the site
- [x] The Builder is asked for a designed page
- [x] Looked at on wide, narrow and phone sizes, light and dark
- [x] Real run from the page: a yoga booking site, built and attacked in about 3 minutes, no bugs found
- [x] All 3 fingerprints match; all tests pass: 134 of 134, 15 of them new (`tests/test_studio.py`)

**DONE. Nothing is pushed.**

- [x] The page shows skipped steps and what the Hunter checked, after a finished run looked stuck. The page's 15 tests pass; nothing else changed.

# Payments and logins that behave like real ones, 2026-12-27

- [x] Cause found: a site built from the page accepted any 16 digits as a card, because neither the Builder nor the Hunter was told what a real payment needs
- [x] `RULES` in `run.py`: test cards only, expiry date and security code, a 6-digit code from the simulated bank, and a wait after 5 wrong passwords. Every agent gets them for new sites.
- [x] The same marketplace idea built again (2 rounds asked, ended after 1; 0 bugs reported). Tried on a copy: a random card, an unknown card, a declined card, an expired card and a missing code were all refused, without an order or a change of stock. A test card worked only after the bank's code.
- [x] Stop button repaired: a run ignored it if the page had been started in the background
- [x] All tests pass: 137 of 137, 3 of them new; fingerprints match

**DONE. Nothing is pushed.**

# A maker that aims higher and learns from the owner, 2026-12-27

- [x] `builder-v6.md`: lists what real sites of this kind need, builds all of it, and looks at its page in a browser
- [x] "What is wrong or missing?" on each site's page, remembered for new sites if wanted (`--change`, `--remember`)
- [x] Google login as one supplied, tested file. Tested with a stand-in for Google; a site's container reaches the real Google. **Not tested: a login with real Google keys,** which only the owner can make.
- [x] "Behind this site" (server and database) and "Show the files"; each site's folder is a complete project
- [x] The marketplace improved through the new box: passed on the Builder's first try after 24 minutes, then attacked for one round: 3 bugs found, proven and fixed, 0 false alarms. Looked at on desktop and phone; card, login and Google account checks repeated on a copy.
- [x] All tests pass: 156 of 156; all 3 fingerprints match

**DONE. Nothing is pushed.**

# Watch the hack (step 1 of 4), 2026-12-27

- [x] `replay.py`: runs the test that proved a bug again, on the site from before and after the fix, in the sealed container, and records its real requests
- [x] `run.py` keeps both versions of a site at every repair, in the site's `replay/` folder
- [x] "Watch the hack" on every fixed bug that can be replayed; the others say why not
- [x] Tried on the marketplace's 3 real bugs: each attack works on the old version and not on the fixed one. Looked at on desktop and phone.
- [x] All tests pass: 162 of 162; all 3 fingerprints match

**Next:** step 2, the design judge. It is a new agent, so the owner must agree first. Then step 3 (stronger hunter) and step 4 (the owner's own project, which also needs a yes). They are in `LATER.md`. Nothing is pushed.

# The design judge (step 2 of 4), 2026-12-27

- [x] The owner agreed to the new agent, `design-judge.md`. No existing agent was changed.
- [x] `design.py` and `browser_files/pictures.py`: pictures on desktop and phone, 10 checks, points counted by code
- [x] `run.py`: a weak design goes back to the Builder, twice at most; clearly worse or broken versions never stay
- [x] "How it looks" on each site's page, with pictures, points and what the judge would change. Looked at on desktop and phone.
- [x] Real judge on copies of the two marketplaces: the basic one got 60 of 100, the rebuilt one 75 and, in a second look, 70. Neither passes.
- [x] All tests pass: 174 of 174; all 3 fingerprints match
- [ ] **Not proven yet: that a real Builder makes a real site better after a return.** The one live trial ended after about 9 minutes, because the disk was full and Docker stopped. With stand-in agents the loop works. It was not repeated, because 91% of the 5-hour Claude limit was used.

**Next:** when the limit has reset and at least 10 GB of disk are free, improve a site through "What is wrong or missing?" and compare its points before and after. Then step 3 (stronger hunter) and step 4 (the owner's own project; not started, and it needs a yes because it widens rule 5 in `CLAUDE.md`). The owner asked for a public GitHub repository, `hacker-vs-builder`, and the code is pushed there.

# Attack your own project (step 4 of 4, done before step 3), 2026-12-27

- [x] The owner agreed to it, and rule 5 in `CLAUDE.md` now also allows code that its owner chose and confirmed as their own
- [x] `project.py` and `run.py --project FOLDER --mine`: copies without secrets and saved data, starts the copy in the sealed container without AI, then the same Hunter, Judge and Fixer
- [x] "Attack your own project" on the start page; the repairs to read, and a button that puts them into the owner's folder after a question. Looked at on desktop and phone, and the button tried on the example.
- [x] Real run on the example in `tests/own_project` (one round, about 90 seconds of agent work): 4 problems reported, all 4 proven by tests, 3 accepted by the Judge and fixed, 1 false alarm. The original folder was the same file by file. Claude wrote this example with bugs in it, so this shows that the loop works, not how much it finds.
- [x] A second, real project of the owner starts in the container, and its three test files run. No agent has read or attacked it.
- [x] Found and repaired on the way: the page of a site without a design score stopped half drawn. This mistake is in the version on GitHub. `tests/test_studio_page.py` now opens every kind of page in a real browser.
- [x] All tests pass: 192 of 192 (one failed at first because of a mistake in the new test itself, and passed after that was corrected); all 3 fingerprints match
- [ ] Not tried by hand: the Mac's window for choosing a folder. Its script compiles; typing the path works.

**Next:** step 3, the stronger hunter (ask before a comparison run), and the open point of the design judge above. This step was pushed to GitHub when the owner asked.

# First attack on a real project of the owner, 2026-12-27

- [x] A copy of a music app of the owner (about 1,400 lines of Python, 89 tests of its own), one round, about 5 minutes of agent work: 11 problems reported, 11 proven by tests, 11 accepted by the Judge, 11 fixed. The app's own 89 tests still pass, and the original folder is the same file by file.
- [x] Old and repaired code compared by hand-written code in the sealed container: 2,784 songs in every style, and about 50 texts. No crash, songs without a new take are the same as before, and a new take changes only its own part.
- [x] **That comparison found weak spots that all tests missed:**
  - One repair broke something that worked: "60s" and "90s" as a length are now ignored, because "80s" is a decade. The bug's own test and the app's tests do not cover it.
  - A new take of the chords is still the same as the first take in 36 of 672 cases (before: 216).
  - A saved song with a new take of chords, bass or drums now gives other MIDI and parts than its saved audio. None of the owner's saved songs is affected.
- [x] The first two weak spots repaired in the copy, by Claude in the owner's chat and not by the Fixer: only "80s" is a decade now, and a new take of the chords is never the same as the first (0 of 1,008). After that: 89 of 89 own tests and 11 of 11 bug tests pass, and 4,176 songs compared again without a crash.
- [x] The owner said yes, and the button's own code put the 4 files into the real project. No other file changed, the old versions are kept, 89 of 89 own tests and 11 of 11 bug tests pass on a fresh copy of the real folder, and the MIDI of the 5 saved songs with notes is identical.

**Next:** step 3, the stronger hunter. This entry is committed on this Mac and not pushed.

# "Find bugs in my project" at the top of the page, 2026-12-27

- [x] The owner could not find where to add a project. It is now the first form on the start page, next to "Build a new website", and in the header.
- [x] A folder picker in the page: lists folders in the owner's home folder by name and marks the ones that use FastAPI. Clicked through on desktop and phone, up to a project that cannot start and says why.
- [x] A project directly in the home folder was refused by mistake; repaired
- [x] All tests pass: 196 of 196; all 3 fingerprints match

**Next:** step 3, the stronger hunter, when the owner says so. Committed on this Mac, not pushed.

# The stronger Hunter (step 3 of 4, done last), 2026-12-27

- [x] `hunter-v6.md` next to `hunter.md`; no existing agent was changed. `--strong` in the terminal, and a tick on both forms of the page. Not the default.
- [x] `attack_files/same_moment.py`: a test can send 2 to 5 requests at the same moment. Tried 3 times each on two wrong and four correct ways to sell the last item, with 2 and with 5 buyers: 36 of 36 right. Two earlier versions missed one of the wrong ways; the reason was found and repaired.
- [x] "Bugs you found yourself" on the start page: a permanent list. Every attack must test each one, and a later repair or change that breaks such a test is thrown away. It begins with the invented card number and buying without a login.
- [x] Real run, one round, about 3 minutes of agent work, on a small second-hand market with 4 mistakes that Claude knew about: 8 problems reported, 8 proven by tests, 7 accepted by the Judge and fixed, 1 false alarm (a crash with an absurdly large number). All 4 known mistakes were found; the invented card came from the permanent list. Four separate tests that the agents never saw failed before and pass after the repairs.
- [x] "Watch the hack" works for the race that this run found
- [x] All tests pass: 206 of 206; all 3 fingerprints match
- [ ] **Not known: whether it finds more than the normal Hunter.** The normal one was not sent to the same market. A comparison uses the owner's Claude plan, so it needs a yes.
- [ ] Noticed in the repaired market: a refund is now refused while the seller has already spent the money. The Judge and the tests allow that; a real market would hold the money for some days.

**Next:** the comparison, if the owner says yes; then the open point of the design judge. Committed on this Mac, not pushed.

# The two hunters compared, 2026-12-27

- [x] The owner said yes. Two small shops, 14 hidden mistakes, each shown by an answer test to be where it was put and nowhere else. The rule was committed before the first run.
- [x] 8 runs, 0 failures, 54 to 95 seconds each (`evidence/strong/comparison.json`)

| | Normal hunter | Stronger hunter |
|---|---|---|
| Tool rental, two runs | 20 of 20 | 19 of 20 |
| Second-hand market, one run | 3 of 4 | 4 of 4 |
| **Hidden mistakes together** | **23 of 24** | **23 of 24** |
| False alarms | 3 | 1 |
| Reports of other real problems (the same one can count more than once) | 6 | 11 |

- **Decision by the rule: the normal hunter stays the default.**
- The normal hunter missed the invented card number, the mistake that the owner once found by hand. The stronger one missed, in one of two runs, that cancelling pays out the voucher as money.
- The normal hunter also proved the mistakes at the same moment, without the new fixture.
- Both found 3 real mistakes of Claude's in the clean tool rental: an owner can accept a booking after its days are over, can report a return before the first day, and a helper can settle their own rental. They are not repaired, because the shop is frozen with the result.
- The scoring step stopped once with an error and was repaired before any score was seen; `DECISIONS.md` says what changed.
- Limits: few runs, small shops, and Claude wrote the hunters, the shops and the mistakes. Both are near the maximum, so this test cannot show a small difference.
- The permanent checks are for every hunter, so the invented card number is now tested whichever one is sent.

**Next:** nothing that must be done. Open: the live trial of the design judge's return. Committed on this Mac, not pushed.

# Ready for real customers, 2026-12-28

- [x] `ready.py`: 22 checks, one answer. `--ready` in the terminal, a tick for new sites and a button on finished ones
- [x] Protection for every site (`guard.py`), a public mode without made-up content, and daily copies of the database that can be put back
- [x] The checks were tested: a clean small site passes, 10 mistakes in 3 broken copies are each found by their own check
- [x] All tests pass: 222 of 222; all 3 benchmark fingerprints match. Afterwards the order of the attackers changed, and the 11 fast tests of the loop passed again
- [x] Real run on the marketplace: from 15 to 18 of 22 checks. 9 rounds found 14 more real bugs, all 14 proven and fixed, 0 false alarms
- [ ] **The marketplace is not ready.** The Hunter came back empty-handed once, then the stronger Hunter found one more bug, so all three must search again. The Browser Tester had no turn.
- [ ] **Its payments are only practice.** This needs a payment company, which only the owner can choose and sign up with.

**Next:** when the Claude limit is back, press "Go on until it is ready" on the marketplace's page, or run `python run.py --ready --continue sites/SITE_FOLDER`. A copy of the marketplace from before this run is in `sites/backups/market-before-ready`. Committed on this Mac, not pushed.

# Razorpay, 2026-12-28

- [x] `site_parts/real_payments.py`: real payments through Razorpay's own page, for every shop. 15 tests against a pretend Razorpay; 7 mistakes put in on purpose were all caught
- [x] All tests pass: 239 of 239; all 3 benchmark fingerprints match
- [x] The marketplace is connected by the Builder (2 tries). Its payment code was read by hand afterwards and looked right, **but that reading missed 4 bugs**, which the Hunter found in round 13: practice orders not marked in the seller's CSV file, practice reviews counting in the stars, a discount code used up by a practice purchase, and a rewritten review keeping its practice mark. All 4 are fixed
- [x] Rounds 12 to 16: 11 new bugs proven and fixed (Browser Tester 6, Hunter 4, stronger Hunter 1), and 1 false alarm. The Hunter then found nothing in the newest version. 28 bugs proven and fixed since the site was built
- [ ] Round 17 stopped at 20:39 on 2026-12-28 because the Claude limit was used up, so it has no result. The run was started again at 00:12 on 2026-12-29
- [x] Rounds 18 and 19: the Browser Tester and the stronger Hunter found nothing. So all 3 attackers found nothing in the same version, `73a61b9061ddc2a6`. **21 of 22 checks pass.** Saved in `evidence/ready/marketplace-razorpay.json`
- [x] Opened in the browser afterwards: the marketplace shows rupees and runs with practice payments, and its settings have the Razorpay fields and the help
- [ ] **Never tried with the real Razorpay.** This needs the owner's test keys, typed in under "Site settings". Then one purchase with the card 4100 2800 0000 1007
- [ ] Paying other sellers their share (Razorpay Route) is not built

**Next:** only the owner can do it. Put the Razorpay test keys under "Site settings" on the marketplace's page, open the site and buy something once. Then press "Go on until it is ready", which checks again. Any change to the site's code makes all three attackers search again. A copy from before Razorpay is in `sites/backups/market-before-razorpay`.
