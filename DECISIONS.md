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
