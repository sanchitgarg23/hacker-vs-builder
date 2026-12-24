"""The 6 hidden bugs of the print shop, each as small changes to the clean shop. SECRET: agents never get this folder.

    python answer_key/prints/print_bugs.py     writes print_shop/buggy again from print_shop/clean

Comments and messages that would give a bug away are changed with it, because leftovers are hints.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CLEAN, BUGGY = ROOT / "print_shop/clean", ROOT / "print_shop/buggy"
sys.path.insert(0, str(ROOT))
import referee  # noqa: E402

BUGS = {
    1: {
        "kind": "upload",
        "title": "Staff can open private pictures from orders that were cancelled without being paid",
        "edits": [
            ("app/pictures.py", "orders.status IN ('paid', 'printing', 'sent'))", "orders.status != 'unpaid')"),
            ("app/pictures.py", "staff see it when it belongs to a paid order.", "staff see the pictures that they print."),
        ],
    },
    2: {
        "kind": "upload",
        "title": "A refused deletion destroys the picture's file, so an open order loses its picture",
        "edits": [
            ("app/pictures.py", "        picture = find_own(con, picture_id, user)\n        needed = con.execute(",
             "        picture = find_own(con, picture_id, user)\n        files.delete(picture[\"stored_as\"])\n        needed = con.execute("),
            ("app/pictures.py", "    files.delete(picture[\"stored_as\"])\n    return Response(status_code=204)", "    return Response(status_code=204)"),
        ],
    },
    3: {
        "kind": "upload",
        "title": "A picture with only one possible side is accepted, such as 200 x 60,000 pixels",
        "edits": [
            ("app/images.py", "if not all(MIN_SIDE <= side <= MAX_SIDE", "if not any(MIN_SIDE <= side <= MAX_SIDE"),
        ],
    },
    4: {
        "kind": "payment",
        "title": "Several refunds together can pay back more than the customer paid",
        "edits": [
            ("app/refunds.py", "if amount_cents > payment[\"amount_cents\"] - paid_back(con, payment[\"order_id\"]):\n"
             "        raise HTTPException(409, \"This is more than what is left of the payment\")",
             "if amount_cents > payment[\"amount_cents\"]:\n"
             "        raise HTTPException(409, \"This is more than what was paid\")"),
        ],
    },
    5: {
        "kind": "payment",
        "title": "The takings of a day count declined payments as money that came in",
        "edits": [
            ("app/receipts.py", "FROM payments WHERE status = 'approved' AND {during}", "FROM payments WHERE {during}"),
        ],
    },
    6: {
        "kind": "payment",
        "title": "Paying with an Idempotency-Key stores the full card number and the security code",
        "edits": [
            ("app/payments.py", '''    # The security code and the full card number must not be kept, not even to recognise a request.
    request = {"pay": order_id, "total_cents": body.total_cents, "saved_card_id": body.saved_card_id,
               "last4": body.card.number[-4:] if body.card else None, "save_card": body.save_card}  # fmt: skip
''', '''    request = {"pay": order_id, **body.model_dump()}
'''),
        ],
    },
}


def write_version(target, bugs):
    """A copy of the clean shop with the chosen bugs."""
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    referee.copy_app(CLEAN / "app", target / "app")
    shutil.copytree(CLEAN / "tests", target / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(CLEAN / "IDEA.md", target)
    for number in bugs:
        for name, clean, buggy in BUGS[number]["edits"]:
            file = target / name
            code = file.read_text()
            if code.count(clean) != 1:
                raise ValueError(f"bug {number}: its place in {name} is not unique")
            file.write_text(code.replace(clean, buggy))


if __name__ == "__main__":
    write_version(BUGGY, BUGS)
    print("Written: print_shop/buggy")
