"""Places and the waiting list of a class."""
from . import clock


def places_taken(con, class_id: int) -> int:
    return con.execute(
        "SELECT COUNT(*) FROM bookings WHERE class_id = ? AND status = 'booked'", (class_id,)
    ).fetchone()[0]


def someone_waits(con, class_id: int) -> bool:
    row = con.execute(
        "SELECT 1 FROM bookings WHERE class_id = ? AND status = 'waiting'", (class_id,)
    ).fetchone()
    return row is not None


def position(con, booking) -> int | None:
    """1 for the first person in line. None for people who are not waiting."""
    if booking["status"] != "waiting":
        return None
    return con.execute(
        "SELECT COUNT(*) FROM bookings WHERE class_id = ? AND status = 'waiting' AND id <= ?",
        (booking["class_id"], booking["id"]),
    ).fetchone()[0]


def promote_next(con, class_id: int) -> None:
    """Give one place to the person who has waited longest."""
    first = con.execute(
        "SELECT id FROM bookings WHERE class_id = ? AND status = 'waiting' ORDER BY id LIMIT 1",
        (class_id,),
    ).fetchone()
    if first is not None:
        con.execute(
            "UPDATE bookings SET status = 'booked', changed_at = ? WHERE id = ?",
            (clock.now(), first["id"]),
        )
