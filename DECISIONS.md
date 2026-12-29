# Decisions

- **Python:** `python3` on this Mac is 3.13, and the test image uses the same version. `requirements.txt` has exact versions, used in both places.
- **Claude Code:** `claude` is not on the PATH here. `run.py` looks at `CLAUDE_BIN`, then the PATH, then the copy inside the Claude desktop app.
- **Plan only:** `run.py` removes `ANTHROPIC_*` and `CLAUDE*` settings before it starts an agent, so an API key can never be used by accident.
- **Keeping the answer key secret:** each agent works in a temporary folder outside this project that holds only the site, the contract and its own instructions. I checked that Claude Code refuses to read or write outside that folder with these options. `--restricted` was not used because it ignores the agent files in `.claude/agents/`.
- **A file with a crash is `invalid`,** even if another test in it failed an assert. A broken file proves nothing.
- **Skipped and `xfail` tests are `invalid`.** Only a failed `assert` in the test itself counts as proof.
- **Site crashes become status 500** in tests, so a crash can be proven with an assert.
- **Docker trouble is an error, not `invalid`,** so it never counts as a false alarm.
- **Contract test:** the referee has its own test of the contract and runs it with every site's feature tests.
- **Rounds:** 2 by default. A run ends early when a round finds no real bug and nothing is open.
- **What counts:** "bugs proven" means the referee's test failed and the judge agreed. A test that passes, crashes or is rejected by the judge is a false alarm. Duplicates are counted apart from both.
- **Broken builder output:** the builder gets 3 tries, with the referee's output as feedback.
- **Partly successful repairs are kept** if nothing that worked is broken. The second try then handles the rest.
- **Saving state:** each finding has a status in `results.json`, so `--continue` picks up findings that were reported but not yet proven or judged.
- **Scoring demo runs:** `check_answer.py` uses the answer key. `run.py` never does. A finding counts as the planted bug if its test fails on the original store and passes on the hand-fixed copy.
- **Opening a site:** `open_site.py` runs it in Docker, because AI wrote the code.
- **Test D uses the default 2 rounds,** two runs at a time. The report also says in which round the planted bug was found.
- **Site settings:** `open_site.py` reads `site.env` in the site folder, because the candle store takes its owner's login from outside.

## v2

- **Shared code in the four apps:** they use the same small modules for accounts, sessions, time and the database. Everything else is different.
- **Clean apps:** v1's hackers attacked each one for 2 rounds (`evidence/v2/clean_*`). Real problems were repaired, and two repairs (search in all alphabets, no `/docs` pages) were also made in the apps where nobody reported them.
- **Buggy and scoring versions are generated** by `benchmark/answers/make_versions.py` from the clean apps and one list, so every version differs only in the hidden bugs. After any change there, run that script and Check A again.
- **Leftovers are hints:** code that is unused only because of a hidden bug is removed from the buggy apps.
- **Hidden type "input"** covers hostile input and data leaks.
- **One task text:** v1's hackers and the benchmark use the same `attack_prompt()`. Only the limit differs (4 and 10). The model is set in the agent's temporary copy, so v1's agent files did not change.
- **What `run.py` gained:** the shared functions, and token and cost numbers in its log. The loop is the same.
- **A test that proves two bugs at once** scores only if repairing one bug makes it pass. Otherwise it goes to review.
- **A timeout is a result, a technical failure is not.** Failed runs are noted and repeated at the next start. Tests written before a timeout count.
- **More than 10 findings:** only the first 10 are scored.
- **Frozen instructions:** `benchmark/results/frozen.txt` is a fingerprint of the agents, the task, the contract and the apps. `benchmark.py` refuses to go on if they changed.
- **Three runs at a time.** Seconds are the sum of all runs in a setup, so they do not depend on this.
- **Small test:** the gym app, because it is first in the list.
- **`--setups`** picks setups by name. It changes only which runs are started and shown, so the fingerprint and all earlier results stay valid.

## v2 hard test

These rules come from `V2_HARD_PLAN.md`. They were written here before the first real run and must not change.

- **Pilot:** "One agent" and "One cheap agent" once each. The better of the two decides. 11 or 12 of 12 bugs: too easy, no more runs, the report says that one agent is enough at this size. 3 to 10: good, wait for "continue". 0 to 2: too hard or unfair, stop and show the missed bugs.
- **Full test, 3 repeats:** the team wins if it finds at least 2 more bugs on average than "Same agent x4". It loses if it finds at least 2 fewer. Anything else is too close to tell, and then the cheaper setup is the better choice.
- **This is the last attempt.** The test is not made harder again to let the team win.
- **Own folder:** everything is in `benchmark/hard/`, so the first benchmark's files and fingerprint stay as they were. The switch is `--hard`.
- **Time limit:** 30 minutes for every agent, also the cheap one. It is part of this test's fingerprint.
- **Market app:** card payments are simulated, like in v1. Its agents see feature tests that pass with and without the hidden bugs.
- **One text field per bug quotes the closest sentence of `IDEA.md`,** and Check A2 (`tests/test_v2_c_hard.py`) checks that it is really there. That no sentence states a broken rule directly was checked by reading.
- **Decoys** are noted in `benchmark/hard/answers/market/decoys.json`. Whether a false alarm reports a decoy is decided by reading it, because plain code cannot tell.
- **Attack on the clean app:** all 15 repairs were adopted. By hand I simplified one of them (a column instead of a second table), fixed a crash the judge had rejected as harmless (a huge `shop_id` in a URL), and removed two comments of the fixer that named rules which hidden bugs break. One finding stays rejected: an owner can receive a sixth shop by hand-over.
- **Two decoys were replaced:** one was a real bug (paying after the 30 minutes), the other got a visible check in a repair.

## One hunter by default

- **`hunter.md`** has the instructions of `general-hunter.md` word for word; only the name and the model (Sonnet) differ. A test checks this. The old agent files did not change, so both benchmark fingerprints stay valid.
- **Limits for the hunter:** 15 findings and 30 minutes, as in the pilot of the hard test, because it does the work of four. The specialists keep 4 findings and 15 minutes each.
- **`--team` is chosen at each start.** It is not saved with a site. If a team run stops, the printed command to go on includes `--team`.
- **Test B's earlier tests run with `--team`,** because they are about the four specialists. Their checks did not change. Four new tests cover the hunter and the option.
- **Chart:** `benchmark/chart.py` writes an SVG with plain Python, so no new package is needed. Setups that did not run on an app are shown as "not run".

## Ready for GitHub

- **The old README is `docs/USAGE.md`,** and `GITHUB_README.md` became `README.md`.
- **Python 3.11 or newer,** not 3.10: six of the pinned packages need 3.11. The tests were run on 3.13 only.
- **`evidence/`:** the full path of the project folder was replaced with `PROJECT`, and nothing else was changed. Older commits still contain the path.

## v3 small run

- **The team ran once on food, tickets and tasks,** as the user asked. Agents, apps, bugs and scoring are unchanged, and the fingerprint still matches, so the results sit next to the earlier ones.
- **`benchmark/results/summary.json`** now covers all four small apps, repeat 1.

## v4: Browser Tester

- **Runs, decided before the first real one:** first a trial on the plain demo store, to check the plumbing with a real agent. Real page mistakes it finds there are repaired in the clean copy. Then one run on the store with 3 page bugs and one on the clean copy. The 3 bugs and the agent's instructions do not change after the first of those two. A missed bug is reported as missed. A run is repeated only after a technical failure, and the report then says so.
- **The agent sees no code.** Its folder holds only its own instructions and `BROWSER.md`. It works through two tools of its own, `use_site` and `try_test` (`browser_tool.py`, a small MCP server), and everything it writes runs in the sealed browser container.
- **`BROWSER.md` is a file of its own,** because `CONTRACT.md` is part of the benchmark's fingerprint. `referee.py` did not change either; the browser referee is `browser.py`.
- **Time limits never prove a bug.** A failed `assert` is `invalid` if any Playwright limit was reached in the test, also when the test caught the error. Playwright's `expect()` is a time limit, so it cannot prove anything here.
- **3 runs everywhere:** when a bug is proven, after a repair, and for earlier browser bugs. Different results give `unreliable`, which counts as a false alarm. After a repair, all 3 runs must pass.
- **One more page test by the referee** (`browser_files/test_page.py`): the page opens in both sizes without script errors. It runs with the feature tests when the Browser Tester plays, so a repair cannot break the page unseen.
- **`--browser` is an option,** because the browser image takes a few minutes to build and each round gets longer. `--demo-pages` sends only the Browser Tester, so its result is its own.
- **The clean copy** starts from the demo store without v1's planted bug. I repaired page weaknesses before planting: a message that could be off the screen, long addresses, a double click that ordered twice, and a password left in the form after logging in. The trial run found the same mistakes in the plain demo store, except the message, and one that I had missed: the old stock count after a refused order. That is repaired too.
- **The 3 bugs** are a wrong number, a missing message and a layout that does not fit a phone. A broken button was not planted as a kind of its own. They are in `answer_key/pages/`, which `run.py` never reads. `check_pages.py` scores a run with them.

## v5: uploads and simulated payments

- **`hunter-v5.md`** is `hunter.md` word for word, plus two parts: uploaded files and payments. It is another version of the one hunter, not another agent, so only one of the two is ever the default. It was committed before the print shop or any of its bugs existed. It does not change after that.
- **Its two new parts are general questions** about any site with uploads or payments, written without a site in mind.
- **The print shop** is in `print_shop/`, with the same small modules for accounts, sessions, time and the database as the benchmark apps. Its picture checks read the structure of PNG and JPEG files with the standard library, because the referee's image has no picture library and `requirements.txt` stays as it is.
- **The simulated bank** is a part of the site (`bank.py`). It gives the shop a token for a card. The full number and the security code are never stored.
- **`run.py --demo-prints [buggy|clean]`** starts from the print shop, like `--demo-pages` does from the page store.
- **Attack on the clean print shop:** the old hunter found one real mistake in one round (a new picture name lost everything before a slash). Its repair was adopted. I found and repaired one more by reading: the price of a changed order could not be shown when the order already had a discount code. Both have a feature test. The attack was not repeated.
- **Decision rule, written before the first run:** the new instructions become the default only if they find at least 1 more of the 6 bugs and give no more false alarms than the old ones. Otherwise the old ones stay, also after a tie.
- **What the words in the rule mean:** a bug is found if a reported test fails on the buggy shop and passes on the clean shop and on the shop where only that bug is repaired. The judge has no say in this. A false alarm is a report that found no bug and that the referee or the judge rejected. The new hunter's false alarms on both copies count together against the old hunter's on the buggy copy. That is strict on purpose.
- **Other reports:** a real mistake that was not planted, and a duplicate, are neither a bug found nor a false alarm. They are listed in the report. So is a test that proves two bugs at once.
- **Runs:** once each: the old hunter on the buggy copy, the new one on the buggy copy and the new one on the clean copy (`compare_hunters.py`). One round, without repairs. Same task, model (Sonnet), limits (15 reports, 30 minutes) and judge. Then one full run of `run.py --demo-prints` with the chosen hunter and the default of 2 rounds.
- **Nothing is repeated,** except after a technical failure, and then the report says so. Reaching the time limit is a result, not a failure. A missed bug is reported as missed.
- **Frozen after this:** both hunters, the judge, the contract, both copies of the shop, the answers, the referee and the scoring. `evidence/v5/frozen.txt` is their fingerprint, and `compare_hunters.py` refuses to run if it does not match.
- **The 6 bugs** were designed after `hunter-v5.md` was committed, by the same author who wrote it. That is a weakness that the report must name.
- **Result:** 6 bugs each, and 1 false alarm of the new hunter on the clean copy. By the rule, `hunter.md` stays the default. `hunter-v5.md` stays in the project as part of the test.

## Final version for GitHub, 2026-12-25

- **The git history was rewritten once,** to take a private email and a private folder path out of it. The commits now carry a GitHub private address, and the folder path is `PROJECT` in every version of every file. The order, dates, messages and all other content are the same. A backup of the old history is kept outside the project and is not published.
- **Rewriting gives every commit a new id.** The ids quoted in `PROGRESS.md`, the reports and three files in `evidence/` were changed to the new id of the same commit. Nothing else in `evidence/` changed in this step.
- **This project's own git setting** uses the same private address, so later commits do not bring the old one back. The computer's general git setting is unchanged.

## The page, 2026-12-25

- **Asked for after the "last version":** a better interface, where you type an idea and then watch it being built and attacked. No new agent, and no change to the agents, the referee or the benchmark.
- **`studio.py` only starts `run.py` and `open_site.py`** and shows what they save, so a run from the page is the same as a run from the terminal. It uses packages that were already installed.
- **One run at a time,** because runs share the Claude plan, Docker and the disk. One finished site is open at a time.
- **Only this computer can use it.** It listens on 127.0.0.1, refuses other host names, and refuses changes without a header that other websites cannot send. Agents' words are put into the page as text, never as HTML.
- **The Builder's task now asks for a designed page** (`DESIGN` in `run.py`). Its instructions file did not change, and the Builder has no part in the benchmark.
- **A site's own settings** can be saved from the page in `site.env`, which only this user can read. The page never shows saved values again.
- **A saved run without its program** counts as cut off after 31 minutes, one more than an agent's longest time. Until then it may be running in a terminal, so the page does not touch it.
- **A finished run shows which steps were skipped.** With no bugs reported there is nothing to prove, judge or fix, and the first version of the page made that look stuck. It also shows what the Hunter says it checked.

## Rules for payments and logins, 2026-12-27

- **Why:** a marketplace built from the page took any 16 digits as a card, without expiry date, security code or confirmation. Its idea only said "Payments are simulated". The Builder was never told what a real payment needs, so the Hunter had nothing to compare the site with and reported nothing.
- **`RULES` in `run.py`** says how paying by card and logging in must work. It is saved with each new site and added to its idea for every agent, so the Hunter can report a site that breaks it. The agents' files and the words of `attack_prompt` did not change, so the benchmark's fingerprints stay the same.
- **Demo and older sites do not get the rules.** They were not built by them. "Attack it again" on an older site works as before; to get the new payment, build the site again.
- **The simulated bank knows only published test cards,** like the test mode of a real payment service. A random number never works, and nobody has a reason to type a real card.
- **The bank's 6-digit code is shown on the page,** because there is no phone or email service. It shows how the confirmation works, but it does not prove who the buyer is.
- **Email addresses are not checked,** for the same reason. The rules tell the Builder not to pretend that they are.
- **Stop button repaired:** `run.py` ignored a stop if the page had been started in the background, because it inherits "ignore Ctrl-C" there. It now always listens.

## A Builder that aims higher, and learns from the owner, 2026-12-27

- **Why:** the sites were plain, had no Google login, and the maker did not improve by itself. The old Builder was told to build "exactly what the idea needs, and nothing extra", and it never saw its own page.
- **`builder-v6.md`** is another version of the one Builder, not another agent, like `hunter-v5.md` was for the Hunter. `builder.md` did not change and is no longer used. The Builder has no part in the benchmark, so the fingerprints stay the same.
- **It runs on Opus and may take 60 minutes.** It uses more of the Claude plan than before.
- **It writes `NEEDS.md` first:** what real sites of this kind have. The list is saved with the site, and the Hunter, the Judge and the Fixer get it. So a promise that does not work is a bug.
- **It looks at its page** with the browser tool of the Browser Tester, in the same sealed container. The referee's page test (opens on desktop and phone without script errors) now belongs to every new site.
- **"What is wrong or missing?"** (`--continue SITE --change TEXT`) lets the Builder change a finished site. The old site stays until the new one passes the feature tests, the tests of all repaired bugs, and a start on a copy of the owner's saved data. This check signs up and reads every plain address; it cannot see every kind of lost data.
- **`sites/lessons.json`** keeps what the owner found wrong, 30 at most, if "Remember" is ticked. Every new site is built with it. The maker does not judge or change these sentences; the owner can remove them on the start page.
- **The Builder may change feature tests** when the owner's wish changes what they check. It cannot change the tests of repaired bugs or the referee's own tests.
- **Google login** is one supplied file, `site_parts/google_login.py`, copied into every site and put back before every check, so that no agent invents or changes this part. It uses Google's server-side login with a state, a nonce and a one-time secret in a cookie. It is the only exception to "no outside services", so `CONTRACT.md` did not change.
- **The owner's Google keys** are saved once in `sites/google.env`, readable only by this user, and every opened site gets them. A site's code can read them, so they should belong to a Google project that is used for nothing else.
- **An account with the same email address** is taken over by the Google login, and its old password and sessions end. The site never checked that address, but Google did.
- **"Behind this site"** shows the server's addresses and the number of rows in each table, never their contents.
- **A closed site frees its address** before the next one opens, so sites normally open on port 8000, the one that Google is told about.
- **Each site's folder is a complete project** with a README, requirements, `start.py` and its own test fixtures, so it can be moved, shared or run without this program. "Show the files" on the page opens it in the Finder and adds these files to older sites. Its README says that `start.py` runs the AI's code outside the container.

## Watch the hack, 2026-12-27

- **Step 1 of four ideas** that the owner liked in a side chat: attack replay, design judge, stronger hunter, attacking the owner's own projects. The other three are in `LATER.md` until their turn.
- **Nothing is staged and no AI tells the story.** `replay.py` runs the test that proved the bug again and records its requests. The words come from the requests themselves and from the Hunter's own explanation in the test.
- **The site from just before and just after each repair** is kept in `replay/` in the site's folder. Comparing these two, and not today's site, keeps later changes out of the picture. If the site changed since, the test also runs on today's site, and the page warns if it fails there.
- **Where the hack begins** is found by comparing answers. Everything with the same answer on both sites is "the normal way". If the first different answer is only a look at something, the hack begins at the last thing that was sent before it. This is a rule of thumb: it can call a harmless step the hack, but it never changes what is shown.
- **Values that change in every run,** such as tokens and codes, are left out: the old site runs twice, and what differs there is not a difference.
- **"Refused" is said only if the fixed site really refuses.** Many repairs make the site do the right thing instead, and then the page says that.
- **Not possible:** bugs from before today, and bugs of the Browser Tester, because their tests click in a page instead of sending requests. The page says so.
- **The marketplace's three bugs of today** got their old version from a copy made while the Hunter was attacking, before the repair. The replay proves it is the right one: each test fails on it and passes on the repaired site.

## The design judge, 2026-12-27

- **The owner said yes to this new agent.** `design-judge.md` is a new file. No existing agent was changed.
- **Plain code does what plain code can do:** it takes the pictures, measures sideways scrolling, counts the points and decides who passes. The judge only gives 0, 1 or 2 points for each of 10 fixed checks, with a reason. An answer with a missing check or other points does not count.
- **80 of 100, and no 0.** So at most four checks may be only "so-so", and a site that is unusable on a phone never passes.
- **At most 2 returns to the Builder,** because each one costs a lot of a Pro plan. After that the run goes on, and the page says that the design does not pass. A weak design never stops the attack.
- **A new design that is clearly worse is thrown away,** and one that breaks a test never reaches the site. "Clearly" means more than 5 points, because the same marketplace got 75 points in one look and 70 in the next.
- **The judge does not see the code,** like the Browser Tester. It uses the site itself for what the pictures cannot show, such as the cart and the seller's area.
- **Which views are pictured:** the start page, the login, then the page of one item of each kind, then other views, 6 at most. Views with the same text count once. Sites without addresses after `#` get only their start page, and the judge clicks through the rest.
- **It is an opinion.** The page says so.
- **Sites from before today** are judged when the owner next improves them, not before, because it changes the site.

## Attack your own project, 2026-12-27

- **The owner approved widening rule 5** in `CLAUDE.md`: from sites made here to code that its owner chose and confirmed as their own. `--mine`, or the tick on the page, is that confirmation. It cannot be checked, only asked.
- **Python with FastAPI only.** The Referee's tests talk to a FastAPI app directly, so this kind needed no change to the Referee or to any agent. The Hunter, Judge and Fixer are the same files as before.
- **Always a copy.** `original/` is what was copied and `app/` is what the agents repair. The owner's folder changes only through "Put the repairs into my project", which asks first.
- **What stays out of the copy:** files with secrets by name or by content, databases and other saved data, files over 2 MB, links, `.git`, installed packages and instructions for AI tools. The page lists what was left out. This is a filter, not a promise: a secret with an unusual name and form can get through, and Claude would read it.
- **No AI starts the project.** Plain code finds the FastAPI app, installs the packages it lists, and gives it made-up or example settings. If it does not start, the run stops and shows the project's own error.
- **SQLite stands in for other databases,** because the container has no internet and no other servers. A bug that exists only on Postgres is not found.
- **The project's own tests are the feature tests.** Only the ones that pass before the attack count. Agents cannot change tests or requirements; such changes are put back.
- **Putting repairs in** refuses if one of those files changed since the copy, keeps the old files, and never deletes a file.
- **The folder picker is part of the page.** The page's server lists folder names, only in the owner's home folder, and marks the ones that use FastAPI. A first version opened the Mac's own window, but in three tries it could not be shown to appear in front, so it was removed.
- **"Find bugs in my project" is the first thing on the start page,** next to "Build a new website". The owner could not find it lower down.
- **A browser test of the page itself** (`tests/test_studio_page.py`) is new, because a mistake from the design judge step was found today: the page of every site without a design score stopped half drawn. That test fails on the old page and passes now.
- **In a replay, a refused look is the hack itself.** Before, the hack always began at the last thing that was sent.

## The stronger Hunter, 2026-12-27

- **A new agent file, `hunter-v6.md`,** next to `hunter.md`, which did not change. It has everything the old one has, and also plays people: two who want the last item at the same moment, a cheating seller, a customer who wants the money back twice, somebody who does the steps in another order.
- **It is an option, not the default.** The page and the docs say that it has not been compared with the normal one. A comparison uses the owner's Claude plan, so the owner is asked first.
- **"At the same moment" is not left to luck.** Tests get a fixture, `at_the_same_moment`. It holds each request just before it changes data until the others have come as far, so a wrong order that is possible really happens. Sites that let in only one at a time, or check and change in one step, pass. The test carries the fixture in itself, so `referee.py`, its files and `CONTRACT.md` did not change.
- **Such tests run 3 times,** also after a repair, and all 3 results must agree.
- **Its limits:** SQLite only, and no races inside `async` code that waits for something other than the database.
- **Permanent checks are the owner's list,** in `sites/checks.json`, on the start page. It begins with the two bugs that the owner found by hand: an invented card number, and buying without a login. At most 40, oldest out first.
- **Every hunter must answer every check** on new sites, finished sites and own projects: with a test, or with one sentence why it does not apply. No answer, or a broken test, shows as "Not proven" and is asked again in the next round. Practice stores and the benchmark have no such list, so old results stay comparable.
- **A check whose test passes is kept as a test.** A later repair or change that breaks it is thrown away.
- **A check is only as good as its test,** and the Hunter writes it. So the page shows the test.
- **The Judge still decides** about a check that fails. The owner's word starts the search, but does not replace the proof.

## Comparing the two hunters, 2026-12-27 (written before the first run)

- **The owner said yes** to using the Claude plan for this.
- **Two shops:** the small second-hand market with 4 mistakes, and a new tool rental, `tool_shed/`, with 10 mistakes: 7 about rushed or cheating people, 3 ordinary ones. None of the benchmark's apps is used.
- **8 runs:** each hunter searches the rental twice, its clean version once and the market once. Only the search, without repairs. Neither hunter gets the owner's permanent checks.
- **The rule:** the stronger hunter becomes the default only if it finds at least 2 more hidden mistakes in total (of 24), not fewer in either shop, and gives no more false alarms. Otherwise the normal hunter stays the default.
- **Counting is the referee's work:** a report counts for a mistake if its test passes on the clean shop and fails with only that mistake. Reports that fail on the clean shop too go to the judge, mixed and without the hunter's name.
- **Known limits, before any result:** Claude wrote both hunters, the shops and the mistakes. Most mistakes are of the kind that the stronger hunter is told to look for, so this test favours it. It has seen the market once before, in its first try, but keeps no memory. Its instructions did not change after that try.
- **Repaired after the runs, before any score was seen:** the scoring step stopped with an error, because it did not give the judge the output of each test. Only that was repaired, and test results are now kept in a file. The hunters, the shops, the rule and the counting are the same. The 8 searches were not repeated. The first fingerprint is in the commit "Prepare the comparison of the two hunters".
- **Result: a tie, so the normal hunter stays the default.** Both found 23 of 24. The stronger one is an option on the page and with `--strong`.

## Ready for real customers, 2026-12-28

- **The owner asked for it:** sites for real customers, and "no bugs found" must mean that a site is safe to use. The second part cannot be promised by anybody. What can be done is to make "found nothing" worth much more, and to say exactly what was tried.
- **One answer from 22 checks.** All must pass. A check that could not run, or an answer about an older version, counts as not passed.
- **Three attackers must find nothing in the same version:** the Hunter, the stronger Hunter and the Browser Tester. Two of them tied with 23 of 24, but each missed a different mistake, so together they see more than one of them twice. Any repair changes the version, and all three start again. 9 rounds at most, so a site that never gets quiet is "not ready".
- **Plain code does what plain code can do.** `ready_files/probe.py` opens the site in the sealed container and tries the rest. Its checks were tested on a clean small site, which must pass, and on 3 broken copies with 10 mistakes, each of which must be found by its own check and nothing else may fail.
- **Protection is supplied, not written by an agent.** `guard.py` goes around every site: request limits, a size limit, safe headers, only the right address, only HTTPS, daily copies of the database. No agent can weaken it.
- **Open for everybody means a new, empty database** (`data/live.db`), so test accounts and made-up reviews never reach customers.
- **A site with practice cards refuses to open for everybody,** because the test card would buy everything for free. Real payments need a payment company, and only the owner can choose one and sign up.
- **The page has the tick on by default** for a new site, because that is what the owner asked for. It says that it takes long and uses much of the plan.
- **Hosting is not done here.** The README of each site says what a host needs. Nothing is published.
- **The packages are checked against the public OSV list.** Only their public names and versions are sent. Without internet the check is "not proven".
- **No existing agent file changed, and the three benchmark fingerprints still match.** The rules for the Builder grew in `run.py`.
- **After the first real run, one change:** whoever has waited longest searches next. Before, the Hunter always went first after a repair, so in 9 rounds the Browser Tester had no turn.

## Razorpay, 2026-12-28

- **The owner chose Razorpay.** Real payments were not in v1; the owner asked for sites for real customers.
- **Money is handled by a supplied file,** `real_payments.py`, not by the Builder. The site only says what costs how much, and what happens after a payment.
- **Razorpay's own payment page,** reached by a plain form. No card number and no foreign script reaches the site.
- **No webhook.** The site asks Razorpay itself about every open payment, when the buyer comes back and then again and again for 4 days. That is one secret and one setting less for the owner, and a closed browser loses nothing. What the browser brings back is never believed, so its signature is not needed either.
- **The order and the note "paid" are saved in one transaction,** so a crash cannot take money without an order or make two orders. If the shop's own code fails for an hour, the money goes back.
- **Refunds are written down together with the shop's own record and sent afterwards,** with Razorpay's key against double refunds.
- **Test keys only on this computer, live keys only when open for everybody.** Any other mix takes no payments.
- **The practice cards moved into the supplied file,** which refuses them as soon as real keys are there or the site is open for everybody.
- **"Payments" passes only after one whole purchase in Razorpay's own test mode,** with this version of the file. My own tests use a pretend Razorpay, and that is not proof.
- **Paying other sellers their share is not built.** Razorpay Route needs each seller to be checked by Razorpay.

## Going online, 2026-12-29

- **The owner asked for a free deployment** and chose both: a page about the tool, and the marketplace as a demo. Deployment was not in v1.
- **The tool itself is not put online.** Its page starts agents with the owner's Claude account and runs code on the owner's computer, so it stays reachable only from that computer.
- **The page about the tool is plain HTML in `docs/`,** published by GitHub Pages. It uses no scripts and nothing from other websites.
