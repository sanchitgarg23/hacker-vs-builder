"""Adds and changes many products at once from a CSV text."""
import csv
import io

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints, TypeAdapter, ValidationError
from typing import Annotated

from ..core import audit
from ..core.db import Db
from ..core.errors import wrong_input
from ..core.fields import MAX_CENTS, Id, text
from ..people.accounts import User
from . import products, variants
from .categories import Category

MOST_ROWS = 500
COLUMNS = ("sku", "title", "description", "category", "variant", "price_cents", "grams")
Number = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9]{1,9}$")]

router = APIRouter(prefix="/api/shops/{shop_id}/import")


class Upload(BaseModel):
    csv: Annotated[str, StringConstraints(min_length=1, max_length=500_000)]


class Row(BaseModel):
    sku: variants.Sku
    title: text(1, 120)
    description: text(0, 5000)
    category: Category
    variant: text(1, 80)
    price_cents: Number
    grams: Number


ROW = TypeAdapter(Row)


def read_rows(content: str) -> list[Row]:
    reader = csv.DictReader(io.StringIO(content))
    rows, seen = [], set()
    try:
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise wrong_input(f"The first line must be: {','.join(COLUMNS)}")
        for number, values in enumerate(reader, 2):
            if len(rows) >= MOST_ROWS:
                raise wrong_input(f"Send at most {MOST_ROWS} rows at a time")
            if None in values:  # DictReader puts everything after the last column here.
                raise wrong_input(f"Line {number}: there are more than {len(COLUMNS)} values")
            try:
                row = ROW.validate_python(values)
            except ValidationError as error:
                problem = error.errors()[0]
                field = problem["loc"][0] if problem["loc"] else "row"
                raise wrong_input(f"Line {number}, {field}: {problem['msg']}")
            if not 1 <= int(row.price_cents) <= MAX_CENTS or int(row.grams) > 1_000_000:
                raise wrong_input(f"Line {number}: the price or the weight is not possible")
            if row.sku in seen:
                raise wrong_input(f"Line {number}: the SKU {row.sku} is there twice")
            seen.add(row.sku)
            rows.append(row)
    except csv.Error as error:
        raise wrong_input(f"This is not a CSV text: {error}")
    return rows


def store(con, shop_id: int, row: Row) -> bool:
    """Change the variant with this SKU, or add it. True if it is new."""
    price, grams = int(row.price_cents), int(row.grams)
    known = con.execute(
        "SELECT * FROM variants WHERE shop_id = ? AND sku = ?", (shop_id, row.sku)
    ).fetchone()
    texts = {"title": row.title, "description": row.description, "category": row.category}
    if known:
        products.update(con, products.find(con, shop_id, known["product_id"]), texts)
        variants.update(
            con, known, {"name": row.variant, "price_cents": price, "grams": grams}
        )
        return False
    same = con.execute(
        "SELECT * FROM products WHERE shop_id = ? AND title = ? AND status != 'archived' "
        "ORDER BY id LIMIT 1",
        (shop_id, row.title),
    ).fetchone()
    if same:
        product_id = same["id"]
        products.update(con, same, texts)
    else:
        product_id = products.insert(con, shop_id, row.title, row.description, row.category)
    variants.insert(con, shop_id, product_id, row.variant, row.sku, price, grams)
    return True


@router.post("")
def import_products(shop_id: Id, body: Upload, db: Db, user: User):
    """All rows are stored, or none. Rows with the same title become variants of one product."""
    rows = read_rows(body.csv)
    with db.write() as con:
        added = sum(store(con, shop_id, row) for row in rows)
        audit.write(con, shop_id, user["id"], "imported products", f"{len(rows)} rows")
    return {"added": added, "changed": len(rows) - added}
