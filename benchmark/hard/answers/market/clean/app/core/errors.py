"""The answers for requests that cannot be done. Use them as: raise conflict("...")"""
from fastapi import HTTPException

NOT_ALLOWED = "You are not allowed to do this"


def missing(what: str) -> HTTPException:
    return HTTPException(404, f"{what} not found")


def forbidden(why: str = NOT_ALLOWED) -> HTTPException:
    return HTTPException(403, why)


def conflict(why: str) -> HTTPException:
    return HTTPException(409, why)


def wrong_input(why: str) -> HTTPException:
    return HTTPException(422, why)
