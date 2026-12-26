# Ideas for later (not in v1 or v2)

- Run the site in a different process from the tests, so site code cannot touch the test process.
- Browser tests in Safari and Firefox.
- More page bugs, and repeats, to measure how many the Browser Tester misses.
- Tell the customer when the store cannot load its products or gets an error page (`V4_REPORT.md`, part 3).
- Rate-limit and timing attacks.
- A benchmark in which the agents also repair what they find.
- More apps and more repeats, for differences too small to see with 20 bugs.
- Count reported decoys automatically.

## Next ideas, liked by the owner on 2026-12-27

- **Design judge:** scores pictures of the page (desktop and phone) against a strict list and sends the site back to the Builder, a fixed number of times at most. It is a new agent, so ask first.
- **Stronger hunter:** cheating sellers, double refunds, two buyers racing for the last item, and every bug that the owner finds as a permanent check. A new version next to `hunter.md`. Ask before a comparison run, and make it the default only if it really finds more.
- **Attack the owner's own project:** Python and FastAPI only at first, on a copy. It widens rule 5 in `CLAUDE.md`, so ask first.
