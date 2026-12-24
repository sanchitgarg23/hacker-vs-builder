"""Long lists are sent in pages."""
PAGE_SIZE = 50


def window(page: int) -> tuple[int, int]:
    """The values for LIMIT ? OFFSET ?. One more row than a page shows if there is a next page."""
    return PAGE_SIZE + 1, (page - 1) * PAGE_SIZE


def paged(rows: list, page: int, show=dict) -> dict:
    return {
        "items": [show(row) for row in rows[:PAGE_SIZE]],
        "page": page,
        "more": len(rows) > PAGE_SIZE,
    }
