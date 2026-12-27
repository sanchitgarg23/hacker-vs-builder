# Library API

A small API for a town library.

- Members register and log in. The login returns a token for the header `Authorization: Bearer ...`.
- A member can borrow a book while copies are left, see their own loans, extend a loan and bring the book back.
- A loan lasts 14 days. It can be extended twice, by 1 to 14 days each time.
- Loans are private: only the member who borrowed and the staff can see them.
- Staff add books. The first staff member is set with `STAFF_EMAIL`.

Start it with `uvicorn library.main:app` in `backend/`.
