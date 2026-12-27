from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..db import Book, Loan, Member, get_session
from ..security import current_member

router = APIRouter()


class LoanIn(BaseModel):
    book_id: int


class Extension(BaseModel):
    days: int


def show(loan):
    return {"id": loan.id, "book_id": loan.book_id, "due": loan.due.isoformat(), "extended": loan.extended, "returned": loan.returned}


def own_loan(loan_id, member, session):
    loan = session.get(Loan, loan_id)
    if loan is None or loan.member_id != member.id:
        raise HTTPException(404, "There is no such loan")
    return loan


@router.post("/loans", status_code=201)
def borrow(body: LoanIn, member: Member = Depends(current_member), session: Session = Depends(get_session)):
    taken = session.execute(update(Book).where(Book.id == body.book_id, Book.copies > 0).values(copies=Book.copies - 1))
    if not taken.rowcount:
        raise HTTPException(409, "No copy of this book is left")
    loan = Loan(member_id=member.id, book_id=body.book_id, due=date.today() + timedelta(days=14))
    session.add(loan)
    session.commit()
    return show(loan)


@router.get("/loans")
def my_loans(member: Member = Depends(current_member), session: Session = Depends(get_session)):
    return [show(loan) for loan in session.scalars(select(Loan).where(Loan.member_id == member.id))]


@router.get("/loans/{loan_id}")
def one_loan(loan_id: int, member: Member = Depends(current_member), session: Session = Depends(get_session)):
    loan = session.get(Loan, loan_id)
    if loan is None:
        raise HTTPException(404, "There is no such loan")
    return show(loan)


@router.post("/loans/{loan_id}/extend")
def extend(loan_id: int, body: Extension, member: Member = Depends(current_member), session: Session = Depends(get_session)):
    loan = own_loan(loan_id, member, session)
    if loan.returned or loan.extended >= 2:
        raise HTTPException(409, "This loan cannot be extended")
    if body.days > 14:
        raise HTTPException(422, "At most 14 days")
    loan.due += timedelta(days=body.days)
    loan.extended += 1
    session.commit()
    return show(loan)


@router.post("/loans/{loan_id}/return")
def bring_back(loan_id: int, member: Member = Depends(current_member), session: Session = Depends(get_session)):
    loan = own_loan(loan_id, member, session)
    session.execute(update(Book).where(Book.id == loan.book_id).values(copies=Book.copies + 1))
    loan.returned = True
    session.commit()
    return show(loan)
