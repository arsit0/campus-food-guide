from collections.abc import Sequence
from typing import Any


def success_response(data: Any) -> dict[str, Any]:
    return {"data": data}


def paginated_response(
    items: Sequence[Any],
    *,
    page: int,
    page_size: int,
    total: int,
) -> dict[str, Any]:
    if page < 1:
        raise ValueError("page must be greater than or equal to 1")
    if not 1 <= page_size <= 100:
        raise ValueError("page_size must be between 1 and 100")
    if total < 0:
        raise ValueError("total must not be negative")

    total_pages = (total + page_size - 1) // page_size if total else 0
    return {
        "data": {"items": list(items)},
        "meta": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": total_pages,
        },
    }
