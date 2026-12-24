# Hacker vs Builder

**Type a website idea. AI agents build it, attack it, prove each bug with a failing test, and fix it.**

```mermaid
flowchart LR
    A[Your idea] --> B[Builder]
    B --> H[Hunter]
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
| Automated tests of the project itself | 73 pass |

![Bugs found by each setup on each app](benchmark/chart.svg)

### The surprise: I did not need my team of agents

Version 1 had four specialist bug hunters. I built a benchmark to show that the team was better than one agent. It did not show that: one general agent on a cheaper model already found every hidden bug, so there was nothing left for a team to add. I made the single hunter the default and kept the team as an option.

**Read these numbers with care:**

- The full team ran on the four small apps and tied with the single agent on each one: 20 of 20 bugs, 0 false alarms. It did not run on the largest app.
- Each benchmark result is one run.
- Claude wrote the apps and most of the code, planted the bugs, and also hunted them. Bugs made by people may be harder.
- The largest app has about 5,800 lines of Python. This says nothing about much larger projects.

The full method and all limits are in [V2_REPORT.md](V2_REPORT.md).

## How a bug is proven

1. The Hunter reads the code and writes a test that describes the **correct** behaviour.
2. The Referee runs it on the current site. It counts only if an `assert` fails. A crash or a broken test proves nothing.
3. The Judge decides whether the behaviour is really wrong, or whether the test asks for something unreasonable.
4. The Fixer changes the code.
5. The Referee runs the new test, the feature tests and all earlier bug tests. If something that worked is now broken, the repair is thrown away.

## Safety

- Agents get file tools only: no shell and no web access. Each one works in a temporary copy.
- Tests run in Docker without internet, with a read-only disk and with memory, CPU and time limits.
- Agents attack only sites that this project made, on your own computer.

## Try it

You need a Mac, Python 3.11 or newer, Docker Desktop, and Claude Code signed in with a Claude plan. No API key is needed.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Watch it find and fix a planted bug (about a minute)
.venv/bin/python run.py --demo --rounds 1

# Build your own site
.venv/bin/python run.py "An online store for handmade candles"
```

Each run writes a `report.html` that updates while the agents work. All commands are in [docs/USAGE.md](docs/USAGE.md).

## Project map

| Path | What it is |
|---|---|
| `run.py` | The loop: build, hunt, judge, fix |
| `referee.py` | Runs tests in Docker and returns pass, fail or invalid |
| `.claude/agents/` | The instructions for each agent |
| `benchmark.py`, `benchmark/` | The apps with hidden bugs, the scoring and the results |
| `tests/` | Tests of the project itself |
| `evidence/` | Output of the real runs behind the numbers above |

## Limits

- It builds small FastAPI and SQLite sites for learning, not for real customers.
- It tests the server. It does not click through pages in a browser.
- Finding no bugs does not prove that a site is safe.

Built with Python, Docker, pytest, FastAPI and Claude Code. MIT licence, see [LICENSE](LICENSE).
