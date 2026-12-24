"""The orders in which products can be listed."""
SORTS = {
    "newest": "products.created_at DESC, products.id DESC",
    "cheapest": "from_cents, products.id",
    "dearest": "from_cents DESC, products.id",
    "best": "rating.stars DESC NULLS LAST, rating.reviews DESC, products.id",
}
