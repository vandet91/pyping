from typing import TypeVar, Generic, List
from pydantic import BaseModel

T = TypeVar("T")


class PaginationMeta(BaseModel):
    total: int
    page: int
    page_size: int
    total_pages: int


def paginate(items: List, page: int, page_size: int) -> tuple[List, PaginationMeta]:
    total = len(items)
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, total_pages))
    start = (page - 1) * page_size
    end = start + page_size
    return items[start:end], PaginationMeta(total=total, page=page, page_size=page_size, total_pages=total_pages)
