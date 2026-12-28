# Hacker vs Builder

Type a website idea. AI agents build the site, attack it, prove the bugs with tests and fix them.

```
idea -> Builder -> Hunter -> Referee -> Judge -> Fixer -> Referee -> next round
```

The referee is plain code. A bug counts only when a test fails in front of the referee and the judge agrees that the behaviour is wrong.

## What you need

- A Mac with Python 3.11 or newer
- Docker Desktop, running
- Claude Code, signed in with your Claude plan. No API key is used. If `claude` is not on your PATH, the copy inside the Claude desktop app is used. You can also set `CLAUDE_BIN` to its full path.

Run every command in the project folder, not in `docs/`. Set it up once:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

## Use the page

```bash
.venv/bin/python studio.py
```

It opens http://localhost:7700, and only this computer can reach it. At the top, choose "Find bugs in my project" or "Build a new website". For a website, type an idea and press "Build and attack it". The page shows each step, every bug with the test that proves it, and the log. When the run is finished you can open the site, attack it again, or save its settings, such as the owner's login. Ctrl-C stops the page and a run that is still going; you can go on with that run later. If port 7700 is taken, add another number: `studio.py 7800`.

The page starts the same commands as below, one run at a time.

Without Razorpay keys, only test cards work: 4242 4242 4242 4242 or 5555 5555 5555 4444, with any 3 digits and any expiry month that has not passed. 4000 0000 0000 0002 is always declined. The page then shows a simulated bank message with a 6-digit code to type in. After 5 wrong passwords, a login waits 15 minutes. Sites built before 27 December 2026 do not have these rules; build them again to get them.

**Improve a site.** On its page, write what is wrong or missing and press "Improve the site". The Builder changes it, your saved data in it stays, and it is attacked again. With "Remember this for every new site", later sites are built with it too. The start page lists what was remembered.

**How it looks.** After the Builder has finished or changed a site, the design judge looks at it on desktop and phone and gives points for 10 checks. A site needs 80 of 100 and no check with 0 points. If it has less, it goes back to the Builder, twice at most, and then the attack starts in any case. The page shows the pictures, the points and what the judge would still change. To take only the pictures, without AI: `.venv/bin/python design.py sites/SITE_FOLDER pictures`.

**Watch the hack.** Open a fixed bug and press "Watch the hack". The test that proved it runs again on the site from before and after the fix, and the page shows each step and both answers. It works for bugs fixed from 27 December 2026 on. In the terminal: `.venv/bin/python replay.py sites/SITE_FOLDER BUG_ID`.

**Attack your own project.** Under "Find bugs in my project", choose the folder of your own Python project that uses FastAPI, confirm that it is yours, and press "Find the bugs". The agents work on a copy. Files with secrets and saved data stay out of it, and the page lists them; Claude reads the rest, so do not use it on code that you may not share with Claude. When it is finished, read "The repairs" and then, if you want them, press "Put the repairs into my project". It asks first and keeps your old files. If the project does not start, its packages or settings are the usual reason; the page shows the error, and you can type test values under "Test values". Postgres and other databases are replaced by SQLite, and there is no internet inside.

**Bugs you found yourself.** The start page has a list of them, and you can add and remove lines. Every attack must test each one, on new sites, finished sites and your own projects. On a site's page, "Bugs you found before" shows the result and the test for each. When you improve a site, tick "This is a bug: test for it in every attack" to add what you wrote.

**The stronger Hunter.** Tick "Send the stronger Hunter" to send a hunter that also plays rushed and cheating people: two buyers of the last item at the same moment, a seller who changes the price after the sale, a customer who wants the money back twice. In a comparison both hunters found 23 of 24 hidden mistakes, so the normal one stays the default. To see the comparison again: `evidence/strong/comparison.json`.

**Make it ready for real customers.** Leave the tick on when you build a site, or press "Make it ready for customers" on a finished one. A program opens the site the way a host would and tries to break it: thousands of bad requests, password guessing, 40 people at once, a sudden stop, a look for passwords in the database. The Builder repairs what fails. Then three attackers search: the Hunter, the stronger Hunter and the Browser Tester. All three must find nothing in the same version, so after any repair they all start again, 9 rounds at most. The page then says "Ready" or "Not ready yet", with every check and the reason. A check that could not run does not count as passed, and any later change of the site makes the answer old. It can take hours and uses much of your Claude plan. If the limit runs out, press the button again later. To run only the checks, without AI: `.venv/bin/python ready.py sites/SITE_FOLDER`.

**Real payments with Razorpay.** New shops can take real payments through Razorpay's own payment page, so no card number reaches the site. An older shop gets it with "Make it ready for customers".

- *Practice, without keys:* the simulated bank with its test cards, only on your computer.
- *Try it, with test keys:* make a key in Razorpay's Test Mode (it begins with `rzp_test_`), save it under "Site settings", open the site and buy something with Razorpay's test card 4100 2800 0000 1007. No real money moves. The site counts as ready only after one such purchase worked.
- *For customers, with live keys:* Razorpay must approve your account first. The live keys belong only at your host. This page refuses them. Without them a shop refuses to open for everybody.

If something is sold out while the buyer pays, or the buyer pays twice, the money goes back by itself. All money goes to one Razorpay account. If other people sell on your site, paying them their share needs Razorpay Route, which is not built in.

**Get the files.** "Show the files" opens the site's folder, `sites/SITE_FOLDER`. It stays until you delete it, and it is a complete project: its README explains how to run it without Hacker vs Builder. Do not share `site.env` or `data/`.

**Google login.** Every new site has the button. It works after you did this once:

1. Open https://console.cloud.google.com/auth/clients and make a client of the type "Web application".
2. Add `http://localhost:8000/auth/google/callback` under authorized redirect URIs.
3. Copy the client ID and the client secret into "Site settings" of any site. All sites use them. Then open the site again.

## Use the terminal

Build a new site:

```bash
.venv/bin/python run.py "An online store for handmade candles"
```

Use the demo store, which has one planted bug:

```bash
.venv/bin/python run.py --demo --rounds 1
```

Play more rounds on a site, or go on after a stop:

```bash
.venv/bin/python run.py --continue sites/SITE_FOLDER
```

Work until a site is ready for real customers:

```bash
.venv/bin/python run.py --ready --continue sites/SITE_FOLDER
```

Change a finished site, and remember it for new ones:

```bash
.venv/bin/python run.py --continue sites/SITE_FOLDER --change "The look is boring" --remember
```

Attack your own FastAPI project. `--about` says what it should do, and `--start` is needed only if the start is not found:

```bash
.venv/bin/python run.py --project /path/to/your/project --mine --rounds 1 --about "Loans are private" --start main:app
```

See first which files would be copied, without running anything:

```bash
.venv/bin/python project.py /path/to/your/project
```

Open a finished site at http://localhost:8000 (Ctrl-C stops it):

```bash
.venv/bin/python open_site.py sites/SITE_FOLDER
```

Some sites have an owner's login that is set from outside; the top of `app/main.py` says so. Put the settings in `sites/SITE_FOLDER/site.env`, for example `SHOP_OWNER_EMAIL=me@example.com` on one line and `SHOP_OWNER_PASSWORD=...` on the next, before you open the site for the first time.

`--rounds` sets the number of rounds. The default is 2.

One hunter on Sonnet looks for every kind of bug. To send the four specialists instead (access, input and logic bugs on Opus, ordinary bugs on Sonnet), add `--team` to any of these commands:

```bash
.venv/bin/python run.py --demo --rounds 1 --team
```

To send the stronger hunter instead, add `--strong`. It does not work together with `--team`:

```bash
.venv/bin/python run.py --continue sites/SITE_FOLDER --rounds 1 --strong
```

To test the page in a real browser too, on desktop and phone sizes, add `--browser`:

```bash
.venv/bin/python run.py --demo --rounds 1 --browser
```

The first time, this builds a Docker image with Chromium (about 1.4 GB), which takes a few minutes and needs the internet. See only the Browser Tester at work, on a store with 3 page bugs:

```bash
.venv/bin/python run.py --demo-pages --rounds 1
```

`--demo-pages clean` uses the same store without the bugs. `BROWSER.md` has the rules for browser tests.

See the hunter on a print shop with 6 bugs about file uploads and simulated payments (`--demo-prints clean` uses the shop without them):

```bash
.venv/bin/python run.py --demo-prints
```

`hunter-v5.md` has extra instructions about uploads and payments. They are not used by default, because they did not find more: [V5_REPORT.md](../V5_REPORT.md).

Why one hunter is the default: [V2_REPORT.md](../V2_REPORT.md).

Each run has its own folder in `sites/`:

| File | What it is |
|---|---|
| `report.html` | Open it in a browser. It refreshes itself during the run. |
| `results.json` | The same facts as data |
| `app/` | The site |
| `tests/` | Its feature tests |
| `bugs/` | One test for each reported problem |
| `checks/` | One test for each bug that you once found yourself |
| `log.txt` | What happened when, for runs started from the page |

## Check the project itself

These tests (v1's Tests A and B, v2's Checks A, B and A2, v4's browser tests, v5's print shop) need Docker but no Claude usage:

```bash
.venv/bin/python -m pytest tests -v
```

Score a demo run with the answer key:

```bash
.venv/bin/python check_answer.py sites/DEMO_FOLDER
```

Score a run on the store with page bugs:

```bash
.venv/bin/python check_pages.py sites/DEMO_FOLDER
```

Score a run on the print shop, or show the comparison of the two hunters again (it needs the saved runs in `sites/`, which are not in git; the result is in `evidence/v5/comparison.txt`):

```bash
.venv/bin/python check_prints.py sites/DEMO_FOLDER
```

```bash
.venv/bin/python compare_hunters.py --report
```

## Compare a team with one agent (v2)

Four apps in `benchmark/apps/` hide 20 bugs. `benchmark.py` lets one general agent and the team of specialists look for them, and the referee counts.

**Result** ([V2_REPORT.md](../V2_REPORT.md)): one agent, also the cheap one, found all 32 bugs in these four apps and the larger one below. The full team ran on the four small apps and tied there, with 20 of 20 bugs and no false alarms; it did not run on the larger one. Each result is one run, and Claude wrote the apps and the bugs and also hunted them. So this shows that one agent is enough for apps of this size, and it does not show whether a team is better or worse.

Try it without Claude usage:

```bash
.venv/bin/python benchmark.py --dry-run
```

Run what is missing. This uses a lot of your Claude plan; after a stop, the same command goes on:

```bash
.venv/bin/python benchmark.py
```

Show the results so far:

```bash
.venv/bin/python benchmark.py --report
```

A harder test has one large online marketplace with 12 bugs. Add `--hard` to any of these commands:

```bash
.venv/bin/python benchmark.py --hard --report
```

Draw the chart of the report again from the saved results:

```bash
.venv/bin/python benchmark/chart.py
```

Do not open `benchmark/answers/` or `benchmark/hard/answers/` if you want to look for the bugs yourself.

## Good to know

- Open a site for real customers only if its page says "Ready", and do the steps that the page lists first. "Ready" means that it resisted everything that was tried. It does not prove that no bug is left.
- Agents have file tools only, and each works in a temporary copy of the site.
- If your Claude usage limit runs out, the run stops, saves its state and prints the command to go on later.
- If extra usage is turned on in your Claude account, long runs may use it.
- The rules every site follows are in [CONTRACT.md](../CONTRACT.md). Small choices are explained in [DECISIONS.md](../DECISIONS.md).
