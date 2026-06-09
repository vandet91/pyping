from typing import Any
from fastapi.responses import JSONResponse


def ok(data: Any = None, message: str = "OK", pagination: dict | None = None) -> dict:
    resp = {"success": True, "data": data, "message": message}
    if pagination:
        resp["pagination"] = pagination
    return resp


def err(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"success": False, "data": None, "message": message},
    )
