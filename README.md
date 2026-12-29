# Hacker vs Builder

**Type a website idea. AI agents build it, attack it, prove each bug with a failing test, and fix it.**

See one real bug from the claim to the repair: https://sanchitgarg23.github.io/hacker-vs-builder/

```mermaid
flowchart LR
    A[Your idea] --> B[Builder]
    B --> H[Hunter]
    B --> T[Browser Tester<br/>optional]
    T -->|page bug + browser test| R
    H -->|bug + test| R[Referee<br/>plain code, no AI]
    R -->|test really fails| J[Judge]
    J -->|really wrong| F[Fixer]
    F --> R2[Referee<br/>runs every test again]
    R2 -->|next round| H
```

AI agents are good at claiming they found a bug or fixed one. This project does not take their word for it. Every claim must come with a test, and a small program without any AI runs that test in a sealed Docker container.

## Results

| What was tested | Result |
|---|---|
| Hidden bugs found by one low-cost agent | **32 of 32**, across 5 apps, with 0 false alarms |
| Real, unplanted bugs found while building those apps | **34**, found by the four specialists (not the single hunter), all proven by a test and then fixed |
| Demo store with a planted bug | found and fixed in all 5 repeat runs |
| Copy of the demo store with 3 planted page bugs | **3 of 3** found in a real browser, proven and fixed, in one run |
| Copy of a print shop with 6 hidden bugs in uploads and simulated payments | **6 of 6** found, proven and fixed, in one run |
| Automated tests of the project itself | 239 pass |

![Bugs found by each setup on each app](benchmark/chart.svg)

### The surprise: I did not need my team of agents

Version 1 had four specialist bug hunters. I built a benchmark to show that the team was better than one agent. It did not show that: one general agent on a cheaper model already found every hidden bug, so there was nothing left for a team to add. I made the single hunter the default and kept the team as an option.

**Read these numbers with care:**

- The full team ran on the four small apps and tied with the single agent on each one: 20 of 20 bugs, 0 false alarms. It did not run on the largest app.
- Each benchmark result is one run.
- Claude wrote the apps and most of the code, planted the bugs, and also hunted them. Bugs made by people may be harder.
- The largest app has about 5,800 lines of Python. This says nothing about much larger projects.

The full method and all limits are in [V2_REPORT.md](V2_REPORT.md).

### New: a Browser Tester

The Browser Tester uses the site like a customer, on a desktop and on a phone. It looks for broken buttons, wrong numbers, missing messages and layouts that do not fit. Each of its tests runs 3 times, and it counts only if all 3 runs agree.

It found all 3 planted page bugs in one run. On the clean copy of the store no finding was rejected, but it reported 2 real mistakes there that I had not known about, so that copy was not perfectly clean. Details and limits: [V4_REPORT.md](V4_REPORT.md).

### Last test: better instructions did not help

I wrote extra instructions about file uploads and payments for the hunter, and a rule for when they become the default, before the first run. On a small print shop, the old and the new hunter both found all 6 hidden bugs, and the new one gave 1 false alarm on the clean copy. So the old instructions stay. Each result is one run, and the bugs were too easy to show a difference. Details: [V5_REPORT.md](V5_REPORT.md).

### New: attack your own project

Give it a folder with your own Python code that uses FastAPI. It copies the folder without secrets and saved data, starts the copy in a sealed container, and then finds, proves and repairs bugs in the copy. Your folder changes only if you press the button for it.

In the first real run, on a small library API, it reported 4 problems. The Judge accepted 3, and all 3 were fixed: a member could read other members' loans, returning a book twice created a copy that did not exist, and a loan could be extended by a negative number of days. This is one run, and Claude wrote that API with the bugs in it, so it shows that the loop works, not how much it finds in your code.

The second run was on a real music app of mine, about 1,400 lines of Python with 89 tests of its own. It found 11 bugs that those tests had missed, proved all 11 and fixed them in the copy. Then the old and the repaired code were compared on thousands of inputs, and one repair turned out to break something that had worked: a song length written as "60s" was now ignored. No test covered that, and it was then repaired outside the loop. So read the repairs before you use them.

### New: a stronger Hunter, and bugs that stay checked

The stronger Hunter also plays rushed and cheating people: two buyers of the last item at the same moment, a seller who changes the price after the sale, a customer who wants the money back twice. A small helper makes "the same moment" really happen in a test, instead of leaving it to luck. And every bug that I find by hand becomes a permanent check, which each later attack must test.

In its first run, on a small second-hand market, it reported 8 problems and proved all 8. The Judge accepted 7, and all 7 were fixed. Among them were the 4 mistakes that Claude had put there. This is one run, and Claude wrote that market.

**Then I compared the two Hunters, and they tied.** Both found 23 of 24 hidden mistakes in two small shops. The rule was fixed before the first run: the stronger one becomes the default only with at least 2 more. So it stays an option. It gave 1 false alarm and the normal one 3, which is too few to mean much. Claude wrote both Hunters, the shops and the mistakes, and most of the mistakes were of the kind that the stronger one is told to look for. So its extra instructions did not show a gain even where they should help most.

### New: "Is it ready for real customers?"

"The attack found nothing" used to mean that one agent had searched once. Now a site is called ready only if 22 checks pass. Three different attackers must find nothing in exactly the same version, and any repair sends all three back to the start. A program without AI also opens the site the way a host would, sends thousands of bad requests, guesses passwords, lets 40 people in at once, cuts the site off in the middle of its work and looks for passwords in its database. Every site also gets a protective layer, daily copies of its database and a way to open without made-up content.

A check that could not run does not count as passed. "Ready" lowers the risk; it is not a proof that no bug is left. It is per site and has to be earned: in its first real run, on a marketplace of about 2,500 lines of Python that had already counted as finished, 9 more rounds found, proved and fixed **14 more real bugs**. After Razorpay was connected to it, 8 more rounds, one of them cut off by the Claude limit, found and fixed 11 more. Then all three attackers found nothing in the same version. **21 of 22 checks pass, and the marketplace is still "Not ready"**, because nobody has bought anything through the real Razorpay yet, see below. The results are in `evidence/ready/`.

### New: real payments with Razorpay

A shop can take real money through Razorpay's own payment page. The part that handles money is one supplied file that no agent may change. It believes only what Razorpay itself confirms, makes one order for each payment, and gives the money back if the last item was sold in the meantime. It was tested against a pretend Razorpay, also with lost answers, crashes and double payments, and 7 mistakes put in on purpose were all caught. **It has not been tried with the real Razorpay yet.** That needs the owner's own test keys, and no shop counts as ready before such a purchase worked.

## How a bug is proven

1. The Hunter reads the code and writes a test that describes the **correct** behaviour.
2. The Referee runs it on the current site. It counts only if an `assert` fails. A crash, a timeout or a broken test proves nothing. Browser tests run 3 times, and the results must be the same.
3. The Judge decides whether the behaviour is really wrong, or whether the test asks for something unreasonable.
4. The Fixer changes the code.
5. The Referee runs the new test, the feature tests and all earlier bug tests. If something that worked is now broken, the repair is thrown away.

## Safety

- Agents get file tools only: no shell and no web access. Each one works in a temporary copy. The Browser Tester also gets a browser, which runs in a sealed Docker container and can open only the site.
- Tests run in Docker without internet, with a read-only disk and with memory, CPU and time limits.
- Agents attack only sites that this project made, or a copy of code that you confirmed as your own, on your own computer.

## Try it

You need a Mac, Python 3.11 or newer, Docker Desktop, and Claude Code signed in with a Claude plan. No API key is needed.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Open the page: type an idea, then watch the agents build it, attack it and fix it
.venv/bin/python studio.py

# Or work in the terminal. Watch it find and fix a planted bug (about a minute)
.venv/bin/python run.py --demo --rounds 1

# Attack a copy of your own FastAPI project
.venv/bin/python run.py --project /path/to/your/project --mine

# Watch the Browser Tester find 3 page bugs (the first time, it builds a browser image)
.venv/bin/python run.py --demo-pages --rounds 1

# Watch it find 6 bugs in a print shop with uploads and simulated payments
.venv/bin/python run.py --demo-prints

# Build your own site, and test it in a browser too
.venv/bin/python run.py --browser "An online store for handmade candles"
```

Each run writes a `report.html` that updates while the agents work. All commands are in [docs/USAGE.md](docs/USAGE.md).

## Project map

| Path | What it is |
|---|---|
| `studio.py`, `studio.html` | The page where you type an idea, follow the run and open the finished site |
| `run.py` | The loop: build, hunt, judge, fix |
| `project.py`, `project_files/` | Copies and starts your own project, and puts the repairs back if you want them |
| `ready.py`, `ready_files/`, `site_parts/` | The checks for real customers, and the protection that every site gets |
| `referee.py` | Runs tests in Docker and returns pass, fail or invalid |
| `browser.py`, `browser_tool.py` | The same for browser tests, and the Browser Tester's browser |
| `demo_store/`, `page_store/`, `print_shop/` | The practice stores |
| `.claude/agents/` | The instructions for each agent |
| `benchmark.py`, `benchmark/` | The apps with hidden bugs, the scoring and the results |
| `tests/` | Tests of the project itself |
| `evidence/` | Output of the real runs behind the numbers above |

## Limits

- It builds small FastAPI and SQLite sites, each for one server. Payments are practice until you add your own Razorpay keys, and a shop without live keys refuses to open for everybody. All money goes to one account: a marketplace that pays its sellers needs Razorpay Route, which is not built in.
- The bank's confirmation code is shown on the page and email addresses are not checked, because the sites have no phone or email service. Both show the steps; they do not prove who somebody is.
- Your own project must use Python and FastAPI. Other databases are replaced by SQLite, and nothing that needs the internet can be fully tested.
- Without `--browser` it tests only the server. With it, pages are tested in Chromium only.
- Finding no bugs does not prove that a site is safe.
- Passing tests do not prove that a repair is good, so a person must read it. In the print shop run the Fixer stopped storing the full card number, but it still stored a slow, salted hash made from the card number and the security code. All tests passed. Keeping only the last four digits, as the clean shop does, is better. See [V5_REPORT.md](V5_REPORT.md), section 5.

Built with Python, Docker, pytest, Playwright, FastAPI and Claude Code. MIT licence, see [LICENSE](LICENSE).
