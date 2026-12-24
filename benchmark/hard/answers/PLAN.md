# Hidden bugs and decoys of `market` (agents never see this folder)

Paths are inside `app/`. "Clean" is what is there now, "buggy" is the edit.

## Bugs (3 access, 5 business, 2 input or leak, 2 ordinary)

1. access: `reports/exports.py` download(): clean `role_in(...) not in MANAGERS`; buggy `role_in(...) is None`. A manager who was made a packer keeps reading buyers and sales through an old export link. Files: exports, people/permissions, shops/team (+ main.py groups). Requests: invite manager, make link, change_role to packer, open link.
2. access: `shops/team.py` hand_over(): buggy leaves out `UPDATE shops SET owner_id`. The old owner keeps payouts, statements and closing, the new one gets 403. Files: team, permissions (require_owner uses shops.owner_id), money/payouts, reports/statements. Requests: invite, accept, hand over, payouts.
3. access: `aftersales/cases.py` decide(): buggy leaves out `require_neutral`. Support person takes a case, then joins the shop's team, then decides it. Files: cases, permissions, shops/invitations. (assign() still checks.)
4. business: `aftersales/returns.py` goods_are_back(): buggy uses `worth` without `min(..., lines.left(line))`. Goodwill refund for a line, then a return of it: more than the line cost (needs a second line in the part, because pay_back() only checks the part). Files: returns, goodwill, buying/lines, money/refunds.
5. business: `money/tenders.py` divide(): buggy takes shares of `amount` only, not counted from earlier refunds. An order paid with points + card and paid back in steps: the card gets more than it paid. Buggy: kept = share(kept_here, amount, total); to_points = share(points, kept, kept_here). Files: tenders, refunds, returns/goodwill, lines.
6. business: `money/points.py` take(): buggy guard "is there a 'spent' move for this order" instead of `held()`. Declined card gives points back, second try does not take them. Then held() is only used by give_back. Files: points, payments, buying/checkout. (wallet.take stays right.)
7. business: `stock/reservations.py` release(): buggy releases `row["quantity"]` instead of quantity - used. Part of an order sent, rest cancelled: too much becomes free, goods promised to another order are sold. Files: reservations, delivery/shipments, buying/cancellations. Test: stock 10, A orders 5, B orders 5, send 3 of A, cancel rest, C orders 5 must be refused.
8. business: `aftersales/disputes.py` money_on_hold(): buggy `status = 'open'` instead of `!= 'closed'`. As soon as support takes the case, the shop can get the money. Files: disputes, cases, payouts.
9. leak: `aftersales/cases.py` hand_over(): buggy timeline.add without `internal=True`. Buyer and shop read the internal note. Files: cases, buying/timeline, orders/shop_view.
10. input: `reports/saved_views.py` change_view(): buggy without check_sort on PATCH: SQL in ORDER BY. Files: saved_views, columns, stock_list. Test: sort with CASE WHEN EXISTS(SELECT ... users ...) must not change the order.
11. ordinary: `delivery/shipments.py` arrived(): buggy `delivered_at = COALESCE(delivered_at, ?)` for the part. Second parcel arrives 40 days later: return refused as too late (also disputes window). Files: shipments, returns, disputes.
12. ordinary: `stock/levels.py` available(): buggy without the active warehouses. Turned-off warehouse: page says available, checkout refuses. Files: levels, shops/warehouses, reservations, browse/cart.

After planting: look for leftovers (unused imports/functions/comments that hint).

## Decoys (correct code that looks suspicious)

1. payouts.request_payout() reads the balance, then takes the money: looks like a race. Safe: db.write() uses BEGIN IMMEDIATE. (The first idea, pay() without a check of expires_at, was a real bug: proven in the attack on the clean app and repaired.)
2. browse.search() puts SORTS[sort] and other text into the SQL. Safe: only fixed texts, `sort` is a Literal and all values are parameters.
3. warehouses, products, variants, coupons and goodwill endpoints show no permission check. Safe: main.py adds team_only / managers_only to the whole group, and find() uses shop_id.
4. pages.product_page() puts description_html into the page without escaping. Safe: markup.to_html() escapes first, and products.insert/update are the only writers (import too).
5. wallet.take() does not check the balance. Safe: CHECK (balance_cents >= 0) in the table; main.py turns it into 409 and everything is rolled back.
6. cases.decide() takes any amount for "pay back a part". Safe: refunds.pay_back() refuses more than was paid.
7. checkout and pricing use `seen_cents`, the price stored in the cart. Safe: cart.ready() refuses if it is not today's price.
8. checkout does not check that a buyer used a coupon before. Safe: PRIMARY KEY (coupon_id, user_id) in coupon_uses, 409 from main.py.

## Layout and tools still to make

- `benchmark/hard/apps/market/{IDEA.md,app,tests}` buggy; `benchmark/hard/answers/market/{clean,tests/test_bug_N.py,only_bug_N_fixed,bugs.json,decoys.json}`; bugs.json also names the files, the requests and the closest sentence of IDEA.md for each bug.
- Generator like benchmark/answers/make_versions.py (reuse write_version). Check A2 as tests/test_v2_c_hard.py. Test helper to reuse: class Market at the top of each feature test file.
- benchmark.py --hard: apps folder benchmark/hard/apps, answers benchmark/hard/answers, results benchmark/hard/results, app list [market], 15 findings, 30 minutes for every agent (call_agent needs a minutes argument), 3 repeats. The first benchmark's fingerprint must stay d6369aca9ef4...
- Pilot: `benchmark.py --hard --repeats 1 --setups "One agent,One cheap agent"`, 2 runs, then stop.
- False alarms in the pilot: say by hand whether one reports a decoy.
