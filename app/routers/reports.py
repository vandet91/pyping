import csv
import io
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_viewer
from app.database import get_async_session
from app.services.report_service import uptime_report
from app.utils.response import ok

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/uptime")
async def uptime_endpoint(
    days: int = Query(7, ge=1, le=365),
    format: str = Query("json", pattern="^(json|csv)$"),
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    rows = await uptime_report(session, days)
    if format == "json":
        return ok(rows)
    out = io.StringIO()
    fields = ["name", "ip", "device_type", "location", "uptime", "checks", "avg_ms", "max_ms", "outages", "downtime_seconds"]
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=uptime-{days}d.csv"})
