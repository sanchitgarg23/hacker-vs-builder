import hashlib
import hmac
import secrets

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .config import TOKEN_SECRET
from .db import Member, get_session


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.scrypt(password.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()


def check_password(password, stored):
    return hmac.compare_digest(hash_password(password, stored.split("$")[0]), stored)


def sign(member_id):
    return hmac.new(TOKEN_SECRET.encode(), str(member_id).encode(), hashlib.sha256).hexdigest()


def make_token(member_id):
    return f"{member_id}.{sign(member_id)}"


def current_member(authorization: str = Header(""), session: Session = Depends(get_session)):
    member_id, _, signature = authorization.removeprefix("Bearer ").partition(".")
    if not member_id.isdecimal() or not hmac.compare_digest(signature.encode(), sign(member_id).encode()):
        raise HTTPException(401, "Log in first")
    member = session.get(Member, int(member_id))
    if member is None:
        raise HTTPException(401, "Log in first")
    return member


def staff_member(member: Member = Depends(current_member)):
    if not member.staff:
        raise HTTPException(403, "Only for staff")
    return member
