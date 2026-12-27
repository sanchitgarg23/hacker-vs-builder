from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import Book, get_session
from ..security import staff_member

router = APIRouter()


class BookIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    copies: int = Field(ge=1, le=1000)


@router.get("/books")
def books(session: Session = Depends(get_session)):
    return [{"id": b.id, "title": b.title, "copies": b.copies} for b in session.scalars(select(Book).order_by(Book.title))]


@router.post("/books", status_code=201, dependencies=[Depends(staff_member)])
def add_book(body: BookIn, session: Session = Depends(get_session)):
    book = Book(title=body.title, copies=body.copies)
    session.add(book)
    session.commit()
    return {"id": book.id, "title": book.title, "copies": book.copies}
