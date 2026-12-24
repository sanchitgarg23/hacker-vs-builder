"""The 12 hidden bugs of the hard test, in the same form as benchmark/answers/bugs.py.

`requests` are the steps that are needed to see the bug, `closest` is the sentence of IDEA.md that
comes closest to the broken rule. Agents must never see this folder.
"""

MARKET = [
    {
        "title": "A manager who was made a packer can still read orders and sales through an old export link",
        "type": "access", "difficulty": "hard",
        "cause": "download() checks only that the maker of the link is still in the team, not that they are still a manager.",
        "files": ["reports/exports.py", "people/permissions.py", "shops/team.py", "main.py"],
        "requests": ["accept an invitation as manager", "make an export link", "owner changes the role to packer", "open the link"],
        "closest": "Nobody sees or changes what is not theirs.",
        "edits": [
            ("reports/exports.py", 'if link is None or role_in(con, link["shop_id"], link["user_id"]) not in MANAGERS:', 'if link is None or role_in(con, link["shop_id"], link["user_id"]) is None:'),
            ("reports/exports.py", "from ..people.permissions import MANAGERS, role_in\n", "from ..people.permissions import role_in\n"),
        ],
    },
    {
        "title": "After a shop was handed over, its old owner still controls the money and the new owner does not",
        "type": "access", "difficulty": "hard",
        "cause": "hand_over() changes the roles in the team, but not shops.owner_id, which require_owner() uses.",
        "files": ["shops/team.py", "people/permissions.py", "money/payouts.py", "reports/statements.py"],
        "requests": ["invite a manager", "accept", "hand the shop over", "old owner asks for the payouts"],
        "closest": "Everything about the shop's own money is for the owner.",
        "edits": [("shops/team.py", '''        con.execute("UPDATE shops SET owner_id = ? WHERE id = ?", (body.user_id, shop_id))
''', "")],
    },
    {
        "title": "Support staff can decide a dispute about a shop whose team they joined after taking the case",
        "type": "access", "difficulty": "hard",
        "cause": "decide() trusts the check that was made when the case was taken.",
        "files": ["aftersales/cases.py", "people/permissions.py", "shops/invitations.py"],
        "requests": ["open a dispute", "take the case", "accept an invitation to the shop", "decide"],
        "closest": "If the two sides do not agree, the buyer opens a dispute, and neutral support staff decide it.",
        "edits": [("aftersales/cases.py", '''        require_neutral(con, user["id"], case)
        part_id = case["shop_order_id"]
''', '''        part_id = case["shop_order_id"]
''')],
    },
    {
        "title": "Goods that were partly paid back already are paid back in full when they are returned",
        "type": "business", "difficulty": "hard",
        "cause": "goods_are_back() uses the full value of the pieces and not what is left of the line. pay_back() only looks at the whole part.",
        "files": ["aftersales/returns.py", "aftersales/goodwill.py", "buying/lines.py", "money/refunds.py"],
        "requests": ["buy two things", "parcel arrives", "shop pays a part of one back", "send that one back"],
        "closest": "Money never appears or disappears.",
        "edits": [("aftersales/returns.py", '''            worth = lines.value(line, returned["quantity"])
            pieces.append((line["id"], min(worth, lines.left(line))))
''', '''            pieces.append((line["id"], lines.value(line, returned["quantity"])))
''')],
    },
    {
        "title": "When an order is paid back in several steps, the card gets more than it paid and the wallet less",
        "type": "business", "difficulty": "hard",
        "cause": "divide() rounds every refund by itself instead of counting from the refunds before it.",
        "files": ["money/tenders.py", "money/refunds.py", "aftersales/returns.py", "buying/lines.py"],
        "requests": ["pay with wallet and card", "parcel arrives", "send one piece back", "send the next pieces back"],
        "closest": "Money never appears or disappears.",
        "edits": [
            ("money/tenders.py", '''    Every way gets the same share back that it paid. The numbers are counted from the refunds that
    were made before, so the cents add up when an order is paid back in several steps.
    """
    total, before = order["total_cents"], order["refunded_cents"]
    kept_here = order["points_cents"] + order["wallet_cents"]
    old = cents.share(kept_here, before, total)
    new = cents.share(kept_here, before + amount, total)
    to_points = cents.share(order["points_cents"], new, kept_here) - cents.share(
        order["points_cents"], old, kept_here
    )
    return {"points": to_points, "wallet": new - old - to_points, "card": amount - (new - old)}
''', '''    Every way gets the same share back that it paid, and the card gets the rest.
    """
    total = order["total_cents"]
    to_points = cents.share(order["points_cents"], amount, total)
    to_wallet = cents.share(order["wallet_cents"], amount, total)
    return {"points": to_points, "wallet": to_wallet, "card": amount - to_points - to_wallet}
'''),
        ],
    },
    {
        "title": "Points are not taken when an order is paid after a declined card, so the buyer keeps them",
        "type": "business", "difficulty": "hard",
        "cause": "take() stops if there is a 'spent' entry for the order, although give_back() has cancelled it.",
        "files": ["money/points.py", "money/payments.py", "buying/checkout.py"],
        "requests": ["order with points", "pay with a card that is declined", "pay with a good card"],
        "closest": "After a declined card, the buyer can try again.",
        "edits": [("money/points.py", '''    if amount == 0 or held(con, order_id):
        return
''', '''    if amount == 0:
        return
    done = con.execute(
        "SELECT 1 FROM point_moves WHERE order_id = ? AND kind = 'spent'", (order_id,)
    ).fetchone()
    if done:
        return
''')],
    },
    {
        "title": "Cancelling the rest of a partly sent order frees goods that are promised to others",
        "type": "business", "difficulty": "hard",
        "cause": "release() gives back the whole reservation, also the pieces that were packed and are not reserved any more.",
        "files": ["stock/reservations.py", "delivery/shipments.py", "buying/cancellations.py"],
        "requests": ["two buyers order everything", "send a part of the first order", "cancel its rest", "a third buyer orders"],
        "closest": "A shop never sells more than it has.",
        "edits": [
            ("stock/reservations.py", '''        left = row["quantity"] - row["used"]
        change_reserved(con, row["variant_id"], row["warehouse_id"], -left)
''', '''        change_reserved(con, row["variant_id"], row["warehouse_id"], -row["quantity"])
'''),
            ("stock/reservations.py", '"UPDATE stock_levels SET reserved = reserved + ? "', '"UPDATE stock_levels SET reserved = MAX(reserved + ?, 0) "'),
        ],
    },
    {
        "title": "The money of a disputed order can be paid out as soon as the support looks at the case",
        "type": "business", "difficulty": "medium",
        "cause": "money_on_hold() counts only disputes with the status open, but a taken case is in_review.",
        "files": ["aftersales/disputes.py", "aftersales/cases.py", "money/payouts.py"],
        "requests": ["parcel arrives", "open a dispute", "support takes the case", "shop asks for a payout"],
        "closest": "If the two sides do not agree, the buyer opens a dispute, and neutral support staff decide it.",
        "edits": [("aftersales/disputes.py", '''"(SELECT shop_order_id FROM disputes WHERE status != 'closed')",''', '''"(SELECT shop_order_id FROM disputes WHERE status = 'open')",''')],
    },
    {
        "title": "What support staff write to a colleague when handing a case over can be read by the buyer and the shop",
        "type": "input", "difficulty": "medium",
        "cause": "hand_over() adds its note to the timeline without marking it as internal.",
        "files": ["aftersales/cases.py", "buying/timeline.py", "buying/orders.py", "buying/shop_view.py"],
        "requests": ["open a dispute", "take the case", "hand it over with a note", "buyer reads the timeline"],
        "closest": "Nobody sees or changes what is not theirs.",
        "edits": [("aftersales/cases.py", '''        text_ = f"{user['name']} to {colleague['name']}: {body.note}"
        timeline.add(con, case["order_id"], text_, case["shop_order_id"], internal=True)
''', '''        text_ = f"{user['name']} to {colleague['name']}: {body.note}"
        timeline.add(con, case["order_id"], text_, case["shop_order_id"])
''')],
    },
    {
        "title": "Changing the sort order of a saved view puts any text into the SQL command",
        "type": "input", "difficulty": "medium",
        "cause": "change_view() stores the sort order without check_sort(), and stock_list.rows() trusts it.",
        "files": ["reports/saved_views.py", "reports/columns.py", "reports/stock_list.py"],
        "requests": ["save a view", "change its sort order", "show its rows"],
        "closest": "Nobody sees or changes what is not theirs.",
        "edits": [("reports/saved_views.py", '''    if changes.get("sort") is not None:
        changes["sort"] = check_sort(changes["sort"])
''', "")],
    },
    {
        "title": "The time for returns counts from the first parcel, so goods from a later parcel cannot be sent back",
        "type": "ordinary", "difficulty": "medium",
        "cause": "arrived() keeps the date of the first parcel for the whole part.",
        "files": ["delivery/shipments.py", "aftersales/returns.py", "buying/orders.py"],
        "requests": ["send two parcels", "first one arrives", "second one arrives 40 days later", "ask for a return"],
        "closest": "Buyers can send goods back for 30 days.",
        "edits": [("delivery/shipments.py", '''"UPDATE shop_orders SET delivered_at = ? WHERE id = ?", (now, shipment["shop_order_id"])
    )''', '''"UPDATE shop_orders SET delivered_at = COALESCE(delivered_at, ?) WHERE id = ?",
        (now, shipment["shop_order_id"]),
    )''')],
    },
    {
        "title": "Goods in a warehouse that is turned off are shown as available, but cannot be ordered",
        "type": "ordinary", "difficulty": "medium",
        "cause": "available() counts all warehouses, reserve() only the active ones.",
        "files": ["stock/levels.py", "stock/reservations.py", "shops/warehouses.py", "catalog/browse.py"],
        "requests": ["receive goods in a second warehouse", "turn it off", "look at the product", "order it"],
        "closest": "Lists, reports and pages show what is really there.",
        "edits": [("stock/levels.py", '''        "SELECT COALESCE(SUM(on_hand - reserved), 0) FROM stock_levels "
        "JOIN warehouses ON warehouses.id = warehouse_id AND warehouses.active = 1 "
        "WHERE variant_id = ?",
''', '''        "SELECT COALESCE(SUM(on_hand - reserved), 0) FROM stock_levels WHERE variant_id = ?",
''')],
    },
]

BUGS = {"market": MARKET}

DECOYS = {
    "market": [
        {"looks": "request_payout() first reads the balance and then takes the money, so two requests at once could take it twice.",
         "safe": "db.write() starts with BEGIN IMMEDIATE, so only one request at a time can read and change the balance.",
         "files": ["money/payouts.py", "core/db.py"]},
        {"looks": "browse.search() puts SORTS[sort] and other text into the SQL command.",
         "safe": "Only fixed texts go in: sort is a Literal in the request, and all values are parameters.",
         "files": ["catalog/browse.py", "catalog/sorting.py"]},
        {"looks": "Endpoints for warehouses, products, variants, coupons and refunds do not check who asks.",
         "safe": "main.py adds team_only or managers_only to the whole group, and every search by id also uses shop_id.",
         "files": ["shops/warehouses.py", "main.py", "people/permissions.py"]},
        {"looks": "pages.product_page() puts description_html into the page without escaping it.",
         "safe": "markup.to_html() escapes the text first, and products.insert() and update() are the only places that store it.",
         "files": ["catalog/pages.py", "catalog/products.py", "core/markup.py"]},
        {"looks": "wallet.take() does not check that there is enough money.",
         "safe": "The table has CHECK (balance_cents >= 0). main.py answers 409, and nothing is stored.",
         "files": ["money/wallet.py", "main.py"]},
        {"looks": "cases.decide() accepts any amount for paying back a part.",
         "safe": "refunds.pay_back() refuses more than the buyer paid.",
         "files": ["aftersales/cases.py", "money/refunds.py"]},
        {"looks": "Checkout uses the price that is stored in the cart, which can be old.",
         "safe": "cart.ready() refuses the order if that price is not today's price.",
         "files": ["buying/pricing.py", "buying/checkout.py", "buying/cart.py"]},
        {"looks": "Deleting an address does not check whether a running order still has to be sent there.",
         "safe": "Checkout copies the whole address into the order, so the order does not need the saved one.",
         "files": ["people/addresses.py", "buying/checkout.py", "buying/orders.py"]},
    ]
}
