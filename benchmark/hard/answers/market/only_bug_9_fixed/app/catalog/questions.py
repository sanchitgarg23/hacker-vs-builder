"""Questions about a product, answered by its shop. Everybody can read them."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..core import clock
from ..core.db import Db
from ..core.errors import missing
from ..core.fields import Id, Page, text
from ..core.paging import paged, window
from ..people.accounts import User
from ..people.notifications import tell, tell_shop
from ..people.permissions import require_team
from .reviews import find_product

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    text TEXT NOT NULL,
    answer TEXT,
    created_at INTEGER NOT NULL
);
"""

router = APIRouter(prefix="/api")


class Question(BaseModel):
    text: text(1, 1000)


def question_json(row) -> dict:
    return {
        "id": row["id"],
        "by": row["name"],
        "text": row["text"],
        "answer": row["answer"],
        "at": clock.iso(row["created_at"]),
    }


def find(con, question_id: int):
    row = con.execute(
        "SELECT questions.*, users.name, products.title, products.shop_id FROM questions "
        "JOIN users ON users.id = user_id JOIN products ON products.id = product_id "
        "WHERE questions.id = ?",
        (question_id,),
    ).fetchone()
    if row is None:
        raise missing("Question")
    return row


@router.get("/products/{product_id}/questions")
def list_questions(product_id: Id, db: Db, page: Page = 1):
    with db.read() as con:
        find_product(con, product_id)
        rows = con.execute(
            "SELECT questions.*, users.name FROM questions JOIN users ON users.id = user_id "
            "WHERE product_id = ? ORDER BY questions.id DESC LIMIT ? OFFSET ?",
            (product_id, *window(page)),
        ).fetchall()
    return paged(rows, page, question_json)


@router.post("/products/{product_id}/questions", status_code=201)
def ask(product_id: Id, body: Question, db: Db, user: User):
    with db.write() as con:
        product = find_product(con, product_id)
        question_id = con.execute(
            "INSERT INTO questions (product_id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
            (product_id, user["id"], body.text, clock.now()),
        ).lastrowid
        tell_shop(con, product["shop_id"], f"Somebody asked about {product['title']}")
        return question_json(find(con, question_id))


@router.put("/questions/{question_id}/answer")
def answer(question_id: Id, body: Question, db: Db, user: User):
    with db.write() as con:
        question = find(con, question_id)
        require_team(con, user, question["shop_id"])
        con.execute("UPDATE questions SET answer = ? WHERE id = ?", (body.text, question_id))
        tell(con, question["user_id"], f"Your question about {question['title']} was answered")
        return question_json(find(con, question_id))
