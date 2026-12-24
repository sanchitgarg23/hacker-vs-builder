"""The stock of a shop as one list, over all warehouses."""


def rows(con, shop_id: int, sort: str = "title, sku", below: int | None = None) -> list[dict]:
    """The sort order comes from columns.py. `below` leaves only what is running out."""
    found = con.execute(
        "SELECT * FROM (SELECT variants.id AS variant_id, variants.sku, products.title, "
        "variants.name AS variant, variants.price_cents, "
        "COALESCE(SUM(on_hand), 0) AS on_hand, COALESCE(SUM(reserved), 0) AS reserved, "
        "SUM(CASE WHEN warehouses.active = 1 THEN on_hand - reserved ELSE 0 END) AS available "
        "FROM variants JOIN products ON products.id = product_id "
        "LEFT JOIN stock_levels ON stock_levels.variant_id = variants.id "
        "LEFT JOIN warehouses ON warehouses.id = stock_levels.warehouse_id "
        "WHERE variants.shop_id = ? AND products.status != 'archived' GROUP BY variants.id) "
        f"WHERE ? IS NULL OR available < ? ORDER BY {sort}, variant_id",
        (shop_id, below, below),
    ).fetchall()
    return [dict(row) for row in found]
