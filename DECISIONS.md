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
