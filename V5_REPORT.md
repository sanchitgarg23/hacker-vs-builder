# v5 report: file uploads and simulated payments

Date: 24 December 2026. All output below is real and complete in `evidence/v5/`.

## 1. The answer

**The new instructions did not help, so the old ones stay the default.** I taught the hunter about file uploads and payments in a new file, `hunter-v5.md`. Then the old and the new hunter each looked for 6 hidden bugs in a small print shop. Both found all 6. On the clean copy, the new hunter also gave 1 false alarm.

The full run with the old hunter then found, proved and fixed all 6 bugs.

| One run each | Hidden bugs found | False alarms | Seconds | Output tokens |
|---|---|---|---|---|
| Old hunter, buggy copy | 6 of 6 | 0 | 91 | 13,885 |
| New hunter, buggy copy | 6 of 6 | 0 | 85 | 13,245 |
| New hunter, clean copy | none there | 1 | 119 | 16,190 |

No bug was missed. That also means the 6 bugs were too easy to show a difference: when the old hunter already finds everything, a better one cannot do better. This does not prove that the new instructions are useless, only that this test found no reason to use them.

## 2. The rule

It was written in `DECISIONS.md` and committed before the first run (341483d): the new instructions become the default only if they find at least 1 more bug and give no more false alarms than the old ones.

```
Decision: the old instructions stay
```

They fail both parts: 0 more bugs, and 1 false alarm against 0. The false alarm on the clean copy counts, which is strict, because the old hunter was not run there. It makes no difference here: the tie alone decides.

## 3. The 6 hidden bugs

| Hidden bug | Kind | Old hunter | New hunter | Full run |
|---|---|---|---|---|
| Staff can open private pictures from orders that were cancelled without being paid | upload | found | found | fixed |
| A refused deletion destroys the picture's file, so an open order loses its picture | upload | found | found | fixed |
| A picture with only one possible side is accepted, such as 200 x 60,000 pixels | upload | found | found | fixed |
| Several refunds together can pay back more than the customer paid | payment | found | found | fixed |
| The takings of a day count declined payments as money that came in | payment | found | found | fixed |
| Paying with an `Idempotency-Key` stores the full card number and the security code | payment | found | found | fixed |

Each bug has an answer test. I ran all 6 tests on 14 versions of the shop: clean, all bugs, only one bug (6 times) and all but one (6 times). All 84 results were as expected, so each test reacts only to its own bug.

## 4. The false alarm on the clean copy

The new hunter reported that a payment with another card gets the first card's answer, if the client uses the same `Idempotency-Key` again and both cards end in the same four digits. The referee confirmed that the shop does this. The judge rejected it as not really wrong: one key was used for two different requests, the shop compares only the last four digits so that it never keeps a card number, and nobody is charged wrongly. A stricter reader could see it as a small weakness.

## 5. The full run

`python run.py --demo-prints`, with the old hunter and the default of 2 rounds:

```
[23:39:44] Looking for problems: Hunter
[23:41:11] Referee is testing 6 reported problems, one at a time
[23:41:14] Judge is deciding on 6 proven problems
[23:41:37] Fixer is repairing 6 bugs (try 1 of 2)
[23:42:30] Repair kept: 6 of 6 bugs fixed, nothing broken
[23:42:30] Round 2 starts
[23:42:30] Looking for problems: Hunter
[23:44:18] No new real bugs in this round, so the run ends here
[23:44:18] Referee is running the feature tests

Finished. Bugs proven: 6, fixed: 6, still open: 0, false alarms: 0
```

All 6 answer tests pass on the repaired shop, and so do its feature tests (`evidence/v5/full_run_score.json`).

**One repair is weaker than it could be.** The fixer no longer stores the card number, but it stores a slow, salted hash made from the whole request, including the card number and the security code. The clean shop keeps only the last four digits. That is better, because nothing made from a security code should be kept. The tests cannot see this difference; I found it by reading the repair.

## 6. How the test was made

1. **Instructions first.** `hunter-v5.md` is the old hunter word for word, plus two parts with general questions about uploads and payments. It was committed (12704fe) before the print shop existed.
2. **The print shop.** Customers upload PNG or JPEG pictures, share them with a link, order prints with discount codes and pay with a simulated card. Staff print, send and pay back. It has about 1,500 lines of Python.
3. **Attack on the clean copy.** The old hunter found 1 real mistake in one round: renaming a picture to "Holiday 24/12" saved only "12". It was repaired. While reading the code I found and repaired one more, about showing the price of a changed order.
4. **Bugs.** Only then were the 6 bugs designed and planted. The answers are in `answer_key/prints/`, which the agents never get.
5. **Freeze.** Both hunters, the judge, both copies, the answers, the referee and the scoring got a fingerprint. `compare_hunters.py` refuses to run if anything in it changes.

Each run happened once, and none had to be repeated. During the work, Docker crashed because the disk was full. That was before the first agent run, so it did not touch any result.

## 7. Tests

18 new tests (`tests/test_v5_prints.py`) check the bugs, the hidden answers, the scoring and the rule. All 119 tests of the project pass: 101 earlier ones and these 18. Full output: `evidence/v5/all_tests.txt`.

The benchmark, its agents and its results did not change.

## 8. Limits

- **One run each.** There is no measure of luck.
- **The bugs were too easy for this question,** as in the earlier benchmark. I did not make them harder afterwards.
- **I knew the new instructions when I designed the bugs.** The same author, Claude, wrote the instructions, the shop and the bugs, and Claude also hunted them.
- **A small shop.** `IDEA.md` states the rules that four of the bugs break (the pictures of paid orders, the size of a picture, the limit of a refund and the takings), and a hunter can compare the code with it.
- **Payments are simulated.** Nothing here says that a real payment system would be safe.

## 9. Usage

From the attack on the clean copy to the full run, the 5-hour limit went from 12% to 36% and the weekly limit from 24% to 26%. This includes my own work around the runs.
