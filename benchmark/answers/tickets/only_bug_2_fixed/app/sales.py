"""Numbers for the organizer of an event."""
from fastapi import APIRouter

from . import events
from .accounts import User
from .db import Db
from .fields import Id

router = APIRouter(prefix="/api")


@router.get("/events/{event_id}/sales")
def event_sales(event_id: Id, db: Db, user: User):
    with db.read() as con:
        event = events.find_my_event(con, event_id, user)
        rows = con.execute(
            "SELECT ticket_types.name, "
            "COALESCE(SUM(tickets.status != 'refunded'), 0) AS sold, "
            "COALESCE(SUM(tickets.status = 'refunded'), 0) AS refunded, "
            # A used ticket stays used when a cancelled event pays it back.
            "COALESCE(SUM(tickets.used_at IS NOT NULL), 0) AS used, "
            "COALESCE(SUM(CASE WHEN tickets.status != 'refunded' "
            "THEN ticket_types.price_cents END), 0) AS income_cents "
            "FROM ticket_types LEFT JOIN tickets ON ticket_type_id = ticket_types.id "
            "WHERE ticket_types.event_id = ? GROUP BY ticket_types.id ORDER BY ticket_types.id",
            (event_id,),
        ).fetchall()
        types = [dict(row) for row in rows]
        return {
            "title": event["title"],
            "ticket_types": types,
            "sold": sum(kind["sold"] for kind in types),
            "income_cents": sum(kind["income_cents"] for kind in types),
        }
