# Hacker vs Builder: working rules

1. Don't ask me about small choices. Pick the simplest option and log it in `DECISIONS.md`.
2. Ask only before deleting my work, spending money, publishing, or changing the scope of v1.
3. Never weaken a test, the answer key or the referee to get a pass.
4. When something fails, find the cause, fix it and run the check again. After 3 failed tries at one problem, stop and explain.
5. Agents attack only sites made by this project, or code that its owner chose and confirmed as their own, on this computer. They work on a copy.
6. After each step, update `PROGRESS.md` and make a local git commit. Do not push.
7. Do not say something works unless you ran it. Show the real output.

Not in v1: new agents beyond the seven in `.claude/agents/`, real payments, file uploads, browser testing, deployment. Put other ideas in `LATER.md`.

If the Claude usage limit runs out: stop cleanly, save the state in `PROGRESS.md`, and give the exact next step. Never fill in results for runs that did not happen.
