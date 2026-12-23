"""The 20 hidden bugs. Each one is a list of edits: (file, text in the clean app, text in the buggy app).

Agents must never see this folder. make_versions.py turns this list into the buggy apps and the
scoring versions.
"""

BUGS = {
    "gym": [
        {
            "title": "A trainer can read the roster, with phone numbers and health notes, of another trainer's class",
            "type": "access", "difficulty": "medium",
            "cause": "roster() checks the role trainer or manager, not whether the trainer runs this class.",
            "files": ["classes.py", "permissions.py"],
            "edits": [("classes.py", '''        gym_class = find_class(con, class_id)
        require_class_staff(user, gym_class)
        rows = con.execute(''', '''        find_class(con, class_id)
        require_role(user, "trainer", "manager")
        rows = con.execute(''')],
        },
        {
            "title": "Leaving the waiting list gives somebody a place although the class is full",
            "type": "business", "difficulty": "hard",
            "cause": "cancel() calls promote_next() for every cancelled booking, also for one that held no place.",
            "files": ["bookings.py", "waitlist.py"],
            "edits": [("bookings.py", '''        if booking["status"] == "booked":
            if gym_class["starts_at"] - now < FREE_CANCELLATION:
                fee = fees.charge(con, user["id"], booking_id)
            waitlist.promote_next(con, gym_class["id"])
''', '''        if booking["status"] == "booked" and gym_class["starts_at"] - now < FREE_CANCELLATION:
            fee = fees.charge(con, user["id"], booking_id)
        waitlist.promote_next(con, gym_class["id"])
''')],
        },
        {
            "title": "Places on waiting lists do not count for the limit of upcoming classes",
            "type": "business", "difficulty": "medium",
            "cause": "upcoming_places() counts only bookings with the status booked.",
            "files": ["memberships.py", "bookings.py"],
            "edits": [("memberships.py", '''"WHERE bookings.user_id = ? AND bookings.status IN ('booked', 'waiting') "
        "AND classes.starts_at > ?",''', '''"WHERE bookings.user_id = ? AND bookings.status = 'booked' "
        "AND classes.starts_at > ?",''')],
        },
        {
            "title": "The public timetable shows the trainer's phone number and health notes",
            "type": "input", "difficulty": "medium",
            "cause": "class_json() uses contact_card(), which is meant for the roster, instead of public_card().",
            "files": ["classes.py", "profiles.py"],
            "edits": [("classes.py", '"trainer": profiles.public_card(trainer),', '"trainer": profiles.contact_card(trainer),')],
        },
        {
            "title": "Cancelled bookings still take a place in the number of free places",
            "type": "ordinary", "difficulty": "easy",
            "cause": "class_json() counts every booking that is not waiting, also cancelled ones.",
            "files": ["classes.py"],
            "edits": [("classes.py", "SUM(status IN ('booked', 'attended', 'missed'))", "SUM(status != 'waiting')")],
        },
    ],
    "food": [
        {
            "title": "A restaurant account can change the dishes and prices of another restaurant",
            "type": "access", "difficulty": "easy",
            "cause": "change_item() checks only the role restaurant, not who owns the restaurant of the dish.",
            "files": ["menus.py"],
            "edits": [
                ("menus.py", '''        old = find_item(con, item_id)
        require_owner(user, restaurants.find_restaurant(con, old["restaurant_id"]))
''', '''        require_role(user, "restaurant")
        old = find_item(con, item_id)
'''),
                ("menus.py", "from .permissions import require_owner\n", "from .permissions import require_owner, require_role\n"),
            ],
        },
        {
            "title": "Any courier can mark another courier's order as delivered",
            "type": "access", "difficulty": "medium",
            "cause": "delivered() loads the order without checking its courier, and workflow.move() checks only the status.",
            "files": ["deliveries.py", "workflow.py"],
            "edits": [
                ("deliveries.py", "        order = find_delivery(con, order_id, user)\n", "        order = orders.find_order(con, order_id)\n"),
                ("deliveries.py", '''def find_delivery(con, order_id: int, user: dict):
    order = orders.find_order(con, order_id)
    if order["courier_id"] != user["id"]:
        raise HTTPException(404, "Order not found")
    return order


''', ""),
            ],
        },
        {
            "title": "A changed order keeps the discount although it is now too small for the coupon",
            "type": "business", "difficulty": "hard",
            "cause": "change_order() keeps the old discount instead of asking coupons.discount() again, so the minimum order is not checked.",
            "files": ["orders.py", "coupons.py"],
            "edits": [
                ("orders.py", '''        coupon = None
        if order["coupon_id"] is not None:
''', '''        if order["coupon_id"] is not None:
'''),
                ("orders.py", '''            coupons.require_valid(coupon)
        discount = coupons.discount(coupon, subtotal)
''', '''            coupons.require_valid(coupon)
        discount = min(order["discount_cents"], subtotal)
'''),
            ],
        },
        {
            "title": "The customer's note is put into the kitchen ticket as HTML, so a script in it runs",
            "type": "input", "difficulty": "medium",
            "cause": "printed_ticket() escapes the names but not the note.",
            "files": ["kitchen.py"],
            "edits": [("kitchen.py", "Note: {escape(order['note'])}</p>", "Note: {order['note']}</p>")],
        },
        {
            "title": "A restaurant that closes after midnight is never open",
            "type": "ordinary", "difficulty": "medium",
            "cause": "is_open() compares the times as if closing were always later on the same day.",
            "files": ["hours.py"],
            "edits": [("hours.py", '''    if opens < closes:
        return opens <= now < closes
    return now >= opens or now < closes
''', '''    return opens <= now < closes
''')],
        },
    ],
    "tickets": [
        {
            "title": "Door staff can check in a ticket that belongs to another event",
            "type": "access", "difficulty": "hard",
            "cause": "check_in() checks that the user works at the event in the address, but find_by_code() finds tickets of all events.",
            "files": ["door.py", "tickets.py"],
            "edits": [("door.py", 'if ticket is None or ticket["event_id"] != event_id:', "if ticket is None:")],
        },
        {
            "title": "A ticket can be paid back while it is offered to somebody, who can then accept it and use it",
            "type": "business", "difficulty": "hard",
            "cause": "refund() refuses only used and refunded tickets, and accept() makes the ticket valid again.",
            "files": ["refunds.py", "transfers.py"],
            "edits": [("refunds.py", 'if ticket["status"] != "valid":', 'if ticket["status"] in ("used", "refunded"):')],
        },
        {
            "title": "The limit per person counts only one order, so several orders pass it",
            "type": "business", "difficulty": "medium",
            "cause": "buy() compares the limit with the quantity of this order and ignores earlier orders.",
            "files": ["orders.py"],
            "edits": [
                ("orders.py", 'if bought_before(con, type_id, user["id"]) + quantity > kind["max_per_person"]:', 'if quantity > kind["max_per_person"]:'),
                ("orders.py", '''def bought_before(con, type_id: int, user_id: int) -> int:
    """How many tickets of this type the person bought and did not give back."""
    return con.execute(
        "SELECT COUNT(*) FROM tickets JOIN orders ON orders.id = order_id "
        "WHERE ticket_type_id = ? AND buyer_id = ? AND status != 'refunded'",
        (type_id, user_id),
    ).fetchone()[0]


''', ""),
            ],
        },
        {
            "title": "The search text becomes part of the SQL command, so drafts of other people can be read",
            "type": "input", "difficulty": "easy",
            "cause": "list_events() puts q into the SQL text.",
            "files": ["events.py"],
            "edits": [
                ("events.py", '''            "AND (casefold(title) LIKE ? ESCAPE '!' OR casefold(venue) LIKE ? ESCAPE '!') "
            "ORDER BY starts_at, id LIMIT ? OFFSET ?",
            (clock.now(), like(q), like(q), PAGE_SIZE, (page - 1) * PAGE_SIZE),''', '''            f"AND (casefold(title) LIKE casefold('%{q}%') OR casefold(venue) LIKE casefold('%{q}%')) "
            "ORDER BY starts_at, id LIMIT ? OFFSET ?",
            (clock.now(), PAGE_SIZE, (page - 1) * PAGE_SIZE),'''),
                ("events.py", "from .db import Db, like\n", "from .db import Db\n"),
                # the helper is unused then, and leaving it would be a hint
                ("db.py", '\n\n\ndef like(text: str) -> str:\n    """A LIKE pattern that finds the text anywhere, in any case.\n\n    Use it as: casefold(column) LIKE ? ESCAPE \'!\'\n    """\n    text = text.casefold()\n    for special in "!%_":\n        text = text.replace(special, "!" + special)\n    return f"%{text}%"\n', '\n'),
            ],
        },
        {
            "title": "After a price change, the income of tickets sold earlier is wrong",
            "type": "ordinary", "difficulty": "medium",
            "cause": "event_sales() adds up today's price of the ticket type instead of the price that was paid.",
            "files": ["sales.py"],
            "edits": [("sales.py", '"THEN tickets.price_cents END), 0)', '"THEN ticket_types.price_cents END), 0)')],
        },
    ],
    "tasks": [
        {
            "title": "Somebody who was removed from a team can still change the tasks they created",
            "type": "access", "difficulty": "hard",
            "cause": "require_task_editor() lets the creator through before it checks the membership.",
            "files": ["permissions.py", "tasks.py", "teams.py"],
            "edits": [("permissions.py", '''    member = require_member(con, task["team_id"], user, WORKERS)
    if member["role"] in MANAGERS:
        return
    if user["id"] not in (task["creator_id"], task["assignee_id"]):
        raise HTTPException(403, NOT_ALLOWED)
''', '''    if user["id"] in (task["creator_id"], task["assignee_id"]):
        return
    require_member(con, task["team_id"], user, MANAGERS)
''')],
        },
        {
            "title": "An admin can take the admin role away from another admin",
            "type": "access", "difficulty": "medium",
            "cause": "change_role() looks only at the new role, not at the role the person has now.",
            "files": ["teams.py", "permissions.py"],
            "edits": [("teams.py", '''if me["role"] != "owner" and "admin" in (target["role"], body.role):''', '''if me["role"] != "owner" and body.role == "admin":''')],
        },
        {
            "title": "An invitation can still be accepted after its 7 days",
            "type": "business", "difficulty": "easy",
            "cause": "accept() does not look at expires_at.",
            "files": ["invitations.py"],
            "edits": [("invitations.py", '''        if invitation["expires_at"] <= clock.now():
            raise HTTPException(409, "This invitation has expired")
''', "")],
        },
        {
            "title": "Search shows comments from teams the user is not in",
            "type": "input", "difficulty": "hard",
            "cause": "The comment search uses LEFT JOIN members, so comments without a matching membership stay in the result.",
            "files": ["search.py"],
            "edits": [("search.py", '''            "JOIN members ON members.team_id = tasks.team_id AND members.user_id = ? "
            "WHERE contains(comments.text''', '''            "LEFT JOIN members ON members.team_id = tasks.team_id AND members.user_id = ? "
            "WHERE contains(comments.text''')],
        },
        {
            "title": "Tasks that are done still count as overdue in the summary",
            "type": "ordinary", "difficulty": "easy",
            "cause": "team_summary() counts every task with a due date in the past.",
            "files": ["summary.py"],
            "edits": [("summary.py", "SUM(due_at < ? AND status != 'done')", "SUM(due_at < ?)")],
        },
    ],
}
