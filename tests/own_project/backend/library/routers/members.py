from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import STAFF_EMAIL
from ..db import Member, get_session
from ..security import check_password, current_member, hash_password, make_token

router = APIRouter()


class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=200)


@router.post("/register", status_code=201)
def register(body: Credentials, session: Session = Depends(get_session)):
    email = body.email.lower()
    member = Member(email=email, password=hash_password(body.password), staff=email == STAFF_EMAIL.lower())
    session.add(member)
    try:
        session.commit()
    except IntegrityError:
        raise HTTPException(409, "This email address is registered already") from None
    return {"id": member.id, "email": member.email}


@router.post("/login")
def login(body: Credentials, session: Session = Depends(get_session)):
    member = session.scalar(select(Member).where(Member.email == body.email.lower()))
    if member is None or not check_password(body.password, member.password):
        raise HTTPException(401, "Wrong email address or password")
    return {"token": make_token(member.id)}


@router.get("/me")
def me(member: Member = Depends(current_member)):
    return {"id": member.id, "email": member.email, "staff": member.staff}
