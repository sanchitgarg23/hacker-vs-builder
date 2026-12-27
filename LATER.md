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

- **A harder comparison of the two hunters.** They tied, 23 of 24 each, so these shops were too easy to show a difference. It would need a bigger site and mistakes that Claude did not write.
- **Requests at the same moment** in other databases than SQLite, and in `async` code.
- **Compare before and after a repair:** try many ordinary inputs on the old and the repaired code and show every answer that changed. In the first attack on a real project, this found a broken repair that all tests had missed.
- **Attack your own project, more kinds:** real Postgres and migrations instead of SQLite, app factories that need arguments, Flask and Django, and the Browser Tester on the project's own pages.
