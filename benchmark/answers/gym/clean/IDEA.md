Northside Gym: a booking site for gym classes, with memberships, a waiting list and cancellations. No real payments: buying a membership only records it.

People
- Everybody who signs up is a member. The person who runs the server makes trainers and managers with `python -m app.staff`.
- Members keep a profile with a name, phone number, bio and health notes. A trainer's name and bio are public. Phone numbers and health notes are private: besides the person themselves, only the trainer of a class they booked and the managers can see them.

Memberships
- "basic" costs $39 and allows 3 upcoming classes. "plus" costs $69 and allows 10. A place on a waiting list counts as an upcoming class.
- A membership lasts 30 days. Renewing early adds 30 days after the current end, for at most 90 days ahead. Changing plans is possible when the membership has ended.

Classes
- Trainers add classes with a room, a start time, a length and a number of places. A room or a trainer cannot be busy twice at the same time.
- Trainers run only their own classes: change them, cancel them, see the roster and record who came. Managers can do this for every class.
- The timetable is public and shows the free places.

Booking
- Booking needs a membership that covers the class. Nobody can book two classes at the same time.
- When a class is full, members join a waiting list. A place that becomes free goes to the person who has waited longest. A class never has more people than places.
- Cancelling is free until 12 hours before the class. After that it costs $5, also for places that came from the waiting list. Leaving a waiting list is always free.
- With $10 or more in unpaid fees, a member cannot book. Members pay at the front desk, and a manager records it.
- When the gym cancels a class, nobody pays a fee.

Managers see all members and a monthly report.
