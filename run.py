"""Hacker vs Builder: agents build a site, attack it, prove the bugs with tests and fix them.

    python run.py "An online store for handmade candles"
    python run.py --demo
    python run.py --continue sites/SITE_FOLDER

One hunter looks for every kind of bug. Add --team to send four specialists instead.
Add --browser to send the Browser Tester as well. It uses the page like a customer.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import browser
import referee
from report import counts, write_report

HERE = Path(__file__).resolve().parent
SITES = Path(os.environ.get("HVB_SITES", HERE / "sites"))
DEMO_IDEA = "A small online store with signup, login, logout, products and orders."
HUNTER = ["hunter"]
TEAM = ["access-hacker", "input-hacker", "logic-hacker", "bug-finder"]
BROWSER_TESTER = "browser-tester"
TOOLS = "Read,Write,Edit,Glob,Grep"
BROWSER_TOOLS = "mcp__browser__use_site,mcp__browser__try_test"
MINUTES = {"builder": 30, "hunter": 30, "hunter-v5": 30, "browser-tester": 30, "fixer": 15, "judge": 15}  # everyone else: 15
MAX_FINDINGS = {"hunter": 15, "hunter-v5": 15, "browser-tester": 8}  # everyone else: 4
DESIGN = (
    "Make the page look finished, as if a good designer made it for this one subject:\n"
    "- Choose a few colours and a type style that fit the subject, with clear contrast. Use only fonts of the computer.\n"
    "- Give the page a clear order: what the site offers comes first, and the main action is easy to see. "
    "Show logging in and signing up only where they are needed.\n"
    "- Show things as well-spaced cards or rows, not as bare tables and forms. Draw simple pictures with CSS or inline SVG.\n"
    "- Design empty lists, waiting, success and errors too, close to where they happen.\n"
    "- It must work on a phone 375 pixels wide without scrolling sideways, and with the keyboard. Label every field.\n"
    "Working features and correct rules are more important than looks."
)
RULES = (
    "These rules hold for every site that has the thing they are about. If the idea clearly says otherwise, the idea wins.\n\n"
    "Paying by card. No real bank and no real money are involved, but it works like a real payment:\n"
    "- The form asks for the name on the card, the card number, the expiry date and the security code. "
    "The server checks all four and says which one is wrong.\n"
    "- The simulated bank knows only its test cards. 4242 4242 4242 4242 and 5555 5555 5555 4444 work with any 3-digit "
    "security code and any expiry month that has not passed. 4000 0000 0000 0002 is always declined. "
    "Every other number is refused. The form shows the two working cards and asks people not to type a real one.\n"
    "- After the card is accepted, the buyer must confirm the payment with a new random 6-digit code from the bank. "
    "Until then nothing is paid: there is no order, gift card or booking. A code belongs to one payment of one user, "
    "works once, ends after 5 minutes, and is cancelled after 5 wrong tries.\n"
    "- Nobody has a phone number here, so the server returns the bank's message with the code to the buyer who is paying, "
    "and the page shows it as a simulated bank message. This is intended and is not a leak.\n"
    "- The buyer pays exactly the amount shown when the payment started. Stock, codes and balances are checked again when it "
    "is confirmed. A payment that is refused, cancelled or never confirmed charges nothing and uses up nothing.\n"
    "- The full card number and the security code are never stored and never sent back. Only the last 4 digits may be.\n\n"
    "Accounts:\n"
    "- Buying, selling, booking, managing and seeing private data need a login, and the server checks it each time.\n"
    "- The page asks for a new password twice.\n"
    "- After 5 wrong passwords in a row for one email address, logging in with that address is refused with 429 for "
    "15 minutes, even with the right password. It works the same for an address without an account.\n"
    "- There is no email service, so the site says nothing that suggests that it has checked an email address."
)
BUILD_TRIES = 3
FIX_TRIES = 2


class Stop(Exception):
    """The run cannot go on. The message is for the person at the keyboard."""


# ---------- Claude Code ----------


def find_claude():
    chosen = os.environ.get("CLAUDE_BIN") or shutil.which("claude")
    if chosen:
        return chosen
    app = Path.home() / "Library/Application Support/Claude"
    copies = list(app.glob("claude-code*/**/claude.app/Contents/MacOS/claude"))
    if copies:
        return str(max(copies, key=lambda path: path.stat().st_mtime))
    raise Stop("Claude Code was not found. Install it, or set CLAUDE_BIN to its full path.")


def claude_env():
    """The normal environment, without API keys or settings from another Claude session."""
    keep = {"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN"}
    return {k: v for k, v in os.environ.items() if k in keep or not k.startswith(("CLAUDE", "ANTHROPIC"))}


SIGNED_OUT = "Claude is signed out. Run `claude`, type /login, sign in with your Claude plan and try again."


def check_claude(claude):
    try:
        run = subprocess.run([claude, "auth", "status"], capture_output=True, text=True, timeout=60, env=claude_env())
        signed_in = json.loads(run.stdout).get("loggedIn")
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise Stop(f"Could not check Claude Code ({claude}): {error}")
    if not signed_in:
        raise Stop(SIGNED_OUT)


running = set()
running_lock = threading.Lock()


def stop_agents():
    with running_lock:
        for process in running:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def call_agent(claude, name, prompt, folder, minutes=None, more=()):
    """Run one agent in a folder, with more options for claude if given. Returns a log entry; entry["stop"] is set if the whole run must stop."""
    started = time.time()
    minutes = minutes or MINUTES.get(name, 15)
    command = [
        claude, "-p", "--agent", name, "--tools", TOOLS, "--permission-mode", "acceptEdits",
        "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence",
        "--output-format", "json", *more,
    ]  # fmt: skip
    process = subprocess.Popen(
        command, cwd=folder, env=claude_env(), text=True, start_new_session=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )  # fmt: skip
    with running_lock:
        running.add(process)
    entry = {"agent": name, "ok": False, "stop": None}
    try:
        out, err = process.communicate(prompt, timeout=minutes * 60)
        try:
            answer = json.loads(out)
        except ValueError:
            answer = {"is_error": True, "result": (err or out).strip()[-1000:] or "no output"}
        text = str(answer.get("result") or answer.get("subtype") or "")
        entry["ok"] = not answer.get("is_error") and process.returncode == 0
        entry["summary"] = text[-2000:]
        entry["models"] = sorted(answer.get("modelUsage") or {})
        entry["output_tokens"] = (answer.get("usage") or {}).get("output_tokens")
        entry["usage"] = answer.get("modelUsage")
        entry["cost_usd"] = answer.get("total_cost_usd")
        if not entry["ok"]:
            if re.search(r"\blimit\b.*\breset|hit your .*limit|usage limit|out of .*usage", text, re.I | re.S):
                entry["stop"] = "Claude usage limit reached: " + text[:300]
            elif re.search(r"/login|not logged in|authenticat|oauth", text, re.I):
                entry["stop"] = SIGNED_OUT
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        entry["summary"] = f"Stopped after the time limit of {minutes} minutes."
        entry["timed_out"] = True
    except KeyboardInterrupt:
        stop_agents()
        raise
    finally:
        with running_lock:
            running.discard(process)
    entry["seconds"] = round(time.time() - started)
    return entry


# ---------- What an agent gets ----------


def prepare_folder(folder, site, agent):
    """Fill an agent's folder: the site, its tests, the contract and the agent's own instructions."""
    (folder / ".claude/agents").mkdir(parents=True)
    shutil.copy(HERE / ".claude/agents" / f"{agent}.md", folder / ".claude/agents")
    shutil.copy(HERE / "CONTRACT.md", folder)
    for part in ("tests", "bugs", "new_tests"):
        (folder / part).mkdir()
    if (site / "app").exists():
        referee.copy_app(site / "app", folder / "app")
    for test in site.glob("tests/test_*.py"):
        shutil.copy(test, folder / "tests")


def attack_prompt(idea, limit):
    """The task for everybody who looks for bugs. All hackers get the same words."""
    return (
        f"The site in app/ was built from this idea: {idea}\n\n"
        f"Look for problems in your area. Report at most {limit}, the most serious first. "
        "Reporting none is a valid result.\n\n"
        "For each problem write one file: new_tests/test_1.py, new_tests/test_2.py and so on. In each file:\n"
        "- Start with a docstring. Its first line says what is wrong in one short sentence. "
        "Then say who is harmed and which code causes it.\n"
        "- Write exactly one test function. It must pass on a correct site and fail with an `assert` on this one.\n"
        "- Use a plain `raise RuntimeError(...)` if the preparation goes wrong, so that only the problem itself "
        "can fail an `assert`.\n"
        "- Accept every correct answer the site could give. For example, a refusal may be 403 or 404.\n"
        "- Use only the fixtures described in CONTRACT.md. Do not skip or mark tests.\n\n"
        "Changes to app/ and tests/ are ignored. Finish with one short line for each problem."
    )


def browser_prompt(idea, limit):
    """The task for the Browser Tester."""
    return (
        f"The site was built from this idea: {idea}\n\n"
        f"Use it like a customer and look for problems with the page. Report at most {limit}, the most serious first. "
        "Reporting none is a valid result.\n\n"
        "For each problem write one file: new_tests/test_1.py, new_tests/test_2.py and so on. In each file:\n"
        "- Start with a docstring. Its first line says what is wrong in one short sentence. "
        "Then say who is harmed and what they see.\n"
        "- Write exactly one test function. It must pass on a correct page and fail with an `assert` on this one.\n"
        "- Use a plain `raise RuntimeError(...)` if the preparation goes wrong, so that only the problem itself "
        "can fail an `assert`.\n"
        "- Accept every correct page. For example, do not demand an exact wording or an exact place.\n"
        "- Use only the fixtures described in BROWSER.md. Do not skip or mark tests.\n\n"
        "Finish with one short line for each problem."
    )


def browser_options(site, folder, log):
    """Lets Claude Code start browser_tool.py for this one agent."""
    server = {"command": sys.executable, "args": [str(HERE / "browser_tool.py"), str(site), str(folder), str(log)]}
    return ["--mcp-config", json.dumps({"mcpServers": {"browser": server}}), "--allowedTools", BROWSER_TOOLS]


def is_browser_test(file):
    return file == browser.PAGE_TEST or "_browser_tester_" in file.name


def judge_tests(site, files):
    """Each test goes to the referee that can run it. Results come back in the same order."""
    in_browser = [file for file in files if is_browser_test(file)]
    others = [file for file in files if not is_browser_test(file)]
    results = dict(zip(in_browser, browser.judge_many(site, in_browser)))
    results.update(zip(others, referee.judge_many(site, others)))
    return [results[file] for file in files]


# ---------- One run ----------


class Run:
    def __init__(self, site, state, claude, hackers=HUNTER):
        self.site = site
        self.state = state
        self.claude = claude
        self.hackers = hackers

    @property
    def task(self):
        """The idea, with the rules that this site was built by. Demo and older sites have only their idea."""
        return "\n\n".join(filter(None, [self.state["idea"], self.state.get("rules")]))

    # Saving and talking

    def save(self):
        self.state["updated"] = datetime.now().isoformat(timespec="seconds")
        temporary = self.site / "results.json.new"
        temporary.write_text(json.dumps(self.state, indent=2))
        temporary.replace(self.site / "results.json")
        write_report(self.site / "report.html", self.state)

    def say(self, message):
        print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)
        self.state["now"] = message
        self.save()

    def with_status(self, *statuses):
        return [f for f in self.state["findings"] if f["status"] in statuses]

    # Agents

    @contextmanager
    def workspace(self, agent, bugs=(), new_tests=()):
        """A temporary copy of the site, with nothing else from this project in it."""
        with tempfile.TemporaryDirectory(prefix="hvb-agent-") as name:
            folder = Path(name).resolve()
            if agent == BROWSER_TESTER:  # a customer does not see the code
                (folder / ".claude/agents").mkdir(parents=True)
                (folder / "new_tests").mkdir()
                shutil.copy(HERE / ".claude/agents" / f"{agent}.md", folder / ".claude/agents")
                shutil.copy(browser.RULES, folder)
                yield folder
                return
            prepare_folder(folder, self.site, agent)
            if any(is_browser_test(self.bug_file(finding)) for finding in [*bugs, *new_tests]):
                shutil.copy(browser.RULES, folder)
            for part, findings in (("bugs", bugs), ("new_tests", new_tests)):
                for finding in findings:
                    shutil.copy(self.bug_file(finding), folder / part)
            yield folder

    def bug_file(self, finding):
        return self.site / "bugs" / finding["file"]

    def ask(self, agent, prompt, folder):
        entry = call_agent(self.claude, agent, prompt, folder)
        entry["round"] = self.state["round"]
        self.state["agents"].append(entry)
        self.save()
        if entry["stop"]:
            raise Stop(entry["stop"])
        if not entry["ok"]:
            self.say(f"{agent} did not finish: {entry['summary'][:200]}")
        return entry

    # Building

    def build(self):
        prompt = (
            f"Build this site: {self.task}\n\n"
            "Read CONTRACT.md first. Write app/main.py, app/static/index.html and the feature tests in tests/.\n\n"
            + DESIGN
        )
        with self.workspace("builder") as folder:
            for attempt in range(1, BUILD_TRIES + 1):
                self.say(f"Builder is working (try {attempt} of {BUILD_TRIES})")
                self.ask("builder", prompt, folder)
                problems = self.check_build(folder)
                if not problems:
                    referee.copy_app(folder / "app", self.site / "app")
                    (self.site / "tests").mkdir(exist_ok=True)
                    for test in folder.glob("tests/test_*.py"):
                        shutil.copy(test, self.site / "tests")
                    self.state["built"] = True
                    self.say("The site is built and its feature tests pass")
                    return
                self.say("The site is not ready: " + problems.splitlines()[0])
                prompt = (
                    f"You are building this site: {self.task}\n\n"
                    "Your work so far is in this folder. The referee ran the tests and found the problems below. "
                    "Find the cause of each one and repair it. Change a test only if the test itself is wrong. "
                    "test_contract.py is the referee's own test of CONTRACT.md.\n\n" + problems
                )
        raise Stop(f"The builder could not make a working site in {BUILD_TRIES} tries. See report.html.")

    def check_build(self, folder):
        missing = [p for p in ("app/main.py", "app/static/index.html") if not (folder / p).is_file()]
        if not list(folder.glob("tests/test_*.py")):
            missing.append("tests/test_*.py")
        if missing:
            return "Missing files: " + ", ".join(missing)
        results = referee.judge_many(folder, referee.feature_tests(folder))
        self.state["features"] = {r.file: r.result for r in results}
        bad = [r for r in results if r.result != "pass"]
        if not bad:
            return ""
        return f"{len(bad)} test files do not pass\n\n" + describe(bad)

    def feature_tests(self):
        in_browser = BROWSER_TESTER in self.hackers or any(is_browser_test(self.bug_file(f)) for f in self.state["findings"])
        return referee.feature_tests(self.site) + ([browser.PAGE_TEST] if in_browser else [])

    def check_features(self):
        self.say("Referee is running the feature tests")
        results = judge_tests(self.site, self.feature_tests())
        self.state["features"] = {r.file: r.result for r in results}
        self.save()

    # Attacking

    def attack(self):
        names = {"hunter": "Hunter", "hunter-v5": "Hunter", BROWSER_TESTER: "Browser Tester", "access-hacker": "Hackers and the bug finder"}
        who = " and ".join(names[agent] for agent in self.hackers if agent in names)
        self.say(f"Looking for problems: {who}")
        reviewed = self.with_status("fixed", "open", "duplicate", "false_alarm")
        known = "\n".join(f"- {f['title']} ({f['status'].replace('_', ' ')})" for f in reviewed)
        limits = {agent: MAX_FINDINGS.get(agent, 4) for agent in self.hackers}
        prompts = {}
        for agent, limit in limits.items():
            prompts[agent] = (browser_prompt if agent == BROWSER_TESTER else attack_prompt)(self.task, limit)
            if known:
                prompts[agent] += "\n\nThese were already reviewed. Do not report them again:\n" + known
        with ThreadPoolExecutor(len(self.hackers)) as pool:
            try:
                entries = list(pool.map(lambda agent: self.hack(agent, prompts[agent]), self.hackers))
            except KeyboardInterrupt:
                stop_agents()  # otherwise leaving this block would wait for them
                raise
        for entry, tests in entries:
            limit = limits[entry["agent"]]
            entry["round"] = self.state["round"]
            entry["reported"] = min(len(tests), limit)
            self.state["agents"].append(entry)
            if len(tests) > limit:
                entry["summary"] += f"\n(Only the first {limit} of {len(tests)} test files were used.)"
            for number, code in enumerate(tests[:limit], 1):
                self.add_finding(entry["agent"], number, code)
        self.save()
        for entry, _ in entries:
            if entry["stop"]:
                raise Stop(entry["stop"])
            if not entry["ok"]:
                self.say(f"{entry['agent']} did not finish: {entry['summary'][:200]}")
        if not any(entry["ok"] for entry, _ in entries):
            raise Stop("Nobody could finish looking for problems, so this round proves nothing. See report.html.")

    def hack(self, agent, prompt):
        with self.workspace(agent, bugs=self.with_status("fixed", "open")) as folder:
            log = self.site / f"browser_round_{self.state['round']}.jsonl"
            more = browser_options(self.site, folder, log) if agent == BROWSER_TESTER else ()
            entry = call_agent(self.claude, agent, prompt, folder, more=more)
            files = sorted(folder.glob("new_tests/test_*.py"), key=lambda p: (len(p.name), p.name))
            files = [p for p in files if p.is_file() and not p.is_symlink()] if entry["ok"] else []
            return entry, [p.read_text(errors="replace") for p in files]

    def add_finding(self, agent, number, code):
        round_number = self.state["round"]
        name = f"r{round_number}_{agent.replace('-', '_')}_{number}"
        finding = {
            "id": name,
            "file": f"test_{name}.py",
            "agent": agent,
            "round": round_number,
            "title": title_of(code),
            "status": "new",
            "reason": "",
        }
        self.bug_file(finding).parent.mkdir(exist_ok=True)
        self.bug_file(finding).write_text(code)
        self.state["findings"].append(finding)

    # Proving

    def prove(self):
        new = self.with_status("new")
        if not new:
            return
        self.say(f"Referee is testing {len(new)} reported problems, one at a time")
        for finding, result in zip(new, judge_tests(self.site, [self.bug_file(f) for f in new])):
            finding["referee"], finding["detail"] = result.result, result.detail
            if result.result == "fail":
                finding["status"] = "proven"
            else:
                finding["status"] = "false_alarm"
                finding["reason"] = {
                    "pass": "The site already behaves correctly.",
                    "invalid": "The test is broken, so it proves nothing.",
                    "unreliable": "Its 3 runs gave different results, so it proves nothing.",
                }[result.result]
        self.save()

    def browser_note(self, findings):
        if not any(is_browser_test(self.bug_file(f)) for f in findings):
            return ""
        return "Tests with browser_tester in their name run in a real browser. BROWSER.md explains them.\n\n"

    # Judging

    def decide(self):
        waiting = self.with_status("proven")
        if not waiting:
            return
        self.say(f"Judge is deciding on {len(waiting)} proven problems")
        accepted = self.with_status("open", "fixed")
        prompt = (
            f"The site in app/ was built from this idea: {self.task}\n\n"
            "Each finding below has a test in new_tests/ that fails on this site. Decide on each one.\n\n"
            + "\n\n".join(
                f"## {f['id']}\nTest: new_tests/{f['file']}\nClaim: {f['title']}\nOutput:\n{f['detail'][-1500:]}"
                for f in waiting
            )
            + "\n\n"
            + self.browser_note(waiting)
        )
        if accepted:
            prompt += "Accepted earlier, with tests in bugs/ (a new finding can be a duplicate of an open one):\n"
            prompt += "\n".join(f"- {f['id']}: {f['title']} ({f['status']})" for f in accepted) + "\n\n"
        prompt += (
            "Write verdicts.json: a JSON list with one object for each finding above, like this:\n"
            '[{"id": "the finding", "verdict": "real", "duplicate_of": null, "reason": "one or two sentences"}]\n'
            'The verdict is "real", "not_real" or "duplicate". For a duplicate, "duplicate_of" is the id to keep, '
            "and that one must be real."
        )
        for _ in range(2):
            with self.workspace("judge", bugs=accepted, new_tests=waiting) as folder:
                self.ask("judge", prompt, folder)
                verdicts = read_verdicts(folder / "verdicts.json", waiting, accepted)
            if verdicts:
                break
            self.say("The judge's answer could not be used")
        else:
            raise Stop("The judge gave no usable verdicts in 2 tries. Continue this run to try again.")
        for finding in waiting:
            verdict = verdicts[finding["id"]]
            finding["reason"] = str(verdict.get("reason", ""))
            finding["status"] = {"real": "open", "not_real": "false_alarm", "duplicate": "duplicate"}[verdict["verdict"]]
            if finding["status"] == "duplicate":
                finding["duplicate_of"] = verdict["duplicate_of"]
        self.save()

    # Fixing

    def fix(self):
        feedback = ""
        for attempt in range(1, FIX_TRIES + 1):
            open_bugs = self.with_status("open")
            if not open_bugs:
                return
            self.say(f"Fixer is repairing {len(open_bugs)} bugs (try {attempt} of {FIX_TRIES})")
            repair = {"round": self.state["round"], "try": attempt, "kept": False, "fixed": []}
            fixed_before = self.with_status("fixed")
            with self.workspace("fixer", bugs=open_bugs + fixed_before) as folder:
                prompt = (
                    f"The site in app/ was built from this idea: {self.task}\n\n"
                    "Repair these proven bugs. Each test fails now and must pass after your repair.\n\n"
                    + "\n\n".join(
                        f"## {f['title']}\nTest: bugs/{f['file']}\nJudge: {f['reason']}\nOutput:\n{f['detail'][-1500:]}"
                        for f in open_bugs
                    )
                    + "\n\n"
                    + self.browser_note(open_bugs)
                    + feedback
                )
                entry = self.ask("fixer", prompt, folder)
                feedback = self.try_repair(folder, open_bugs, fixed_before, repair, entry)
            self.state["repairs"].append(repair)
            self.say(f"Repair {'kept' if repair['kept'] else 'thrown away'}: {repair['reason']}")

    def try_repair(self, folder, open_bugs, fixed_before, repair, entry):
        """Test a repair in the fixer's copy. Only a safe repair reaches the real site."""
        if not entry["ok"]:
            repair["reason"] = "the fixer did not finish"
            return ""
        if not (folder / "app/main.py").is_file():
            repair["reason"] = "app/main.py is gone"
            return "\n\nAn earlier try was thrown away because it removed app/main.py."
        worked = [f for f in self.feature_tests() if self.state["features"].get(f.name) == "pass"]
        worked += [self.bug_file(f) for f in fixed_before]
        # The tests come from the real site, never from the fixer's folder.
        results = judge_tests(folder, worked + [self.bug_file(f) for f in open_bugs])
        broken = [r for r in results[: len(worked)] if r.result != "pass"]
        still_failing = [r for r in results[len(worked) :] if r.result != "pass"]
        now_fixed = [f for f, r in zip(open_bugs, results[len(worked) :]) if r.result == "pass"]
        if broken:
            repair["reason"] = "it broke " + ", ".join(r.file for r in broken)
            return (
                "\n\nAn earlier try was thrown away because it broke things that worked before. "
                "You start again from the original code. This is what broke:\n\n" + describe(broken)
            )
        if not now_fixed:
            repair["reason"] = "it fixed nothing"
            return "\n\nAn earlier try was thrown away because every test still failed:\n\n" + describe(still_failing)
        new, old = self.site / "app.new", self.site / "app.old"
        for leftover in (new, old):
            shutil.rmtree(leftover, ignore_errors=True)
        referee.copy_app(folder / "app", new)
        (self.site / "app").rename(old)
        new.rename(self.site / "app")
        shutil.rmtree(old)
        for finding in now_fixed:
            finding["status"] = "fixed"
            finding["fixed_in_round"] = self.state["round"]
        repair.update(kept=True, fixed=[f["id"] for f in now_fixed])
        repair["reason"] = f"{len(now_fixed)} of {len(open_bugs)} bugs fixed, nothing broken"
        return "\n\nYour last repair was kept, but these tests still fail:\n\n" + describe(still_failing)

    def check_duplicates(self):
        """A duplicate whose test still fails after its twin was fixed is shown as still open."""
        fixed = {f["id"] for f in self.with_status("fixed")}
        check = [f for f in self.with_status("duplicate") if f["duplicate_of"] in fixed]
        for finding, result in zip(check, judge_tests(self.site, [self.bug_file(f) for f in check])):
            if result.result == "fail":
                finding["status"] = "open"
                finding["detail"] = result.detail
                finding["reason"] += " (Its test still fails after the other bug was fixed.)"
        self.save()

    # The whole loop

    def play(self, rounds):
        if not self.state["built"]:
            self.build()
        self.check_features()
        bad = [name for name, result in self.state["features"].items() if result != "pass"]
        if bad:
            self.say("Warning: these feature tests do not pass: " + ", ".join(bad))
        for _ in range(rounds):
            self.state["round"] += 1
            self.say(f"Round {self.state['round']} starts")
            before = len(self.state["findings"])
            self.attack()
            self.prove()
            self.decide()
            self.fix()
            self.check_duplicates()
            fresh = self.state["findings"][before:]
            if not self.with_status("open") and all(f["status"] == "false_alarm" for f in fresh):
                self.say("No new real bugs in this round, so the run ends here")
                break
        self.check_features()


# ---------- Small helpers ----------


def describe(results):
    return "\n\n".join(f"### {r.file}: {r.result}\n{r.detail[-2500:]}" for r in results)


def title_of(code):
    match = re.match(r'\s*(?:#.*\n\s*)*[rR]?("""|\'\'\'|"|\')\s*(.+?)\s*(?:\n|\1)', code)
    return match.group(2)[:200] if match else "(no title)"


def read_verdicts(path, waiting, accepted):
    """The judge's verdicts by finding, or None if they are incomplete or contradict each other."""
    try:
        verdicts = {v["id"]: v for v in json.loads(path.read_text())}
        real = {f["id"] for f in accepted} | {i for i, v in verdicts.items() if v["verdict"] == "real"}
        for finding in waiting:
            verdict = verdicts[finding["id"]]
            if verdict["verdict"] not in ("real", "not_real", "duplicate"):
                return None
            if verdict["verdict"] == "duplicate" and verdict.get("duplicate_of") not in real - {finding["id"]}:
                return None
        return verdicts
    except (OSError, ValueError, KeyError, TypeError):
        return None


def new_site(idea, demo, store=HERE / "demo_store"):
    slug = "demo" if demo else re.sub(r"[^a-z0-9]+", "-", idea.lower()).strip("-")[:40].strip("-") or "site"
    base = f"{slug}-{datetime.now():%Y%m%d-%H%M%S}"
    SITES.mkdir(parents=True, exist_ok=True)
    for number in range(1, 100):
        site = SITES / (base if number == 1 else f"{base}-{number}")
        try:
            site.mkdir()
            break
        except FileExistsError:
            continue
    if demo:
        referee.copy_app(store / "app", site / "app")
        shutil.copytree(store / "tests", site / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    return site, {
        "idea": idea,
        "rules": "" if demo else RULES,
        "demo": demo,
        "status": "running",
        "message": "",
        "now": "",
        "started": datetime.now().isoformat(timespec="seconds"),
        "built": demo,
        "round": 0,
        "features": {},
        "findings": [],
        "repairs": [],
        "agents": [],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("idea", nargs="?", help="the website you want")
    what.add_argument("--demo", action="store_true", help="use the demo store instead of building a site")
    what.add_argument("--demo-pages", nargs="?", const="buggy", choices=["buggy", "clean"],
                      help="only the Browser Tester, on the store with 3 page bugs or on its clean copy")  # fmt: skip
    what.add_argument("--demo-prints", nargs="?", const="buggy", choices=["buggy", "clean"],
                      help="the print shop with 6 bugs about uploads and payments, or its clean copy")  # fmt: skip
    what.add_argument("--continue", dest="site", type=Path, metavar="SITE_FOLDER", help="play more rounds on a site")
    parser.add_argument("--rounds", type=int, default=2, help="how many rounds to play (default: 2)")
    parser.add_argument("--team", action="store_true", help="send four specialists instead of one hunter")
    parser.add_argument("--browser", action="store_true", help="also send the Browser Tester")
    options = parser.parse_args()
    if options.rounds < 1:
        parser.error("--rounds must be 1 or more")
    if options.idea is not None and not options.idea.strip():
        parser.error("the idea is empty")
    hackers = [] if options.demo_pages else list(TEAM if options.team else HUNTER)
    if options.browser or options.demo_pages:
        hackers.append(BROWSER_TESTER)

    try:
        referee.prepare()
        if BROWSER_TESTER in hackers and not browser.is_ready():
            print("Building the browser image. This happens once and takes a few minutes.", flush=True)
            browser.prepare()
        claude = find_claude()
        check_claude(claude)
        if options.site:
            site = options.site.resolve()
            try:
                state = json.loads((site / "results.json").read_text())
            except (OSError, ValueError):
                raise Stop(f"{options.site} is not a site folder: it has no readable results.json.")
            state.update(status="running", message="")
        elif options.demo_pages:
            site, state = new_site(DEMO_IDEA, True, HERE / "page_store" / options.demo_pages)
        elif options.demo_prints:
            store = HERE / "print_shop" / options.demo_prints
            site, state = new_site((store / "IDEA.md").read_text().strip(), True, store)
        else:
            site, state = new_site(options.idea or DEMO_IDEA, options.demo)
    except (Stop, referee.DockerProblem) as problem:
        sys.exit(f"Stopped: {problem}")

    run = Run(site, state, claude, hackers)
    print(f"Site:   {site}\nReport: {site / 'report.html'}", flush=True)
    code = 1
    try:
        run.play(options.rounds)
        state["status"], code = "finished", 0
    except (Stop, referee.DockerProblem) as problem:
        state["status"], state["message"] = "stopped", str(problem)
    except KeyboardInterrupt:
        stop_agents()
        state["status"], state["message"] = "stopped", "You stopped the run."
    except BaseException as error:
        stop_agents()
        state["status"], state["message"] = "stopped", f"Unexpected error: {error!r}"
        run.save()
        raise
    state["now"] = ""
    run.save()

    total = counts(state)
    print(
        f"\n{state['status'].capitalize()}. Bugs proven: {total['proven']}, fixed: {total['fixed']}, "
        f"still open: {total['open']}, false alarms: {total['false_alarms']}"
    )
    if state["status"] == "stopped":
        print(f"Stopped: {state['message']}")
        print(f'To go on later: python run.py --continue "{site}"' + (" --team" if options.team else "")
              + (" --browser" if BROWSER_TESTER in hackers else ""))  # fmt: skip
    return code


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.default_int_handler)  # a program started in the background would ignore it
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    sys.exit(main())
