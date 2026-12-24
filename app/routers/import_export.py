from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_async_session
from app.models.device import Device
from sqlalchemy import select
from app.services.import_service import import_devices
from app.services.export_service import export_csv, export_excel, export_json, export_yaml
from app.auth.dependencies import require_admin, require_viewer
from app.utils.response import ok

router = APIRouter(tags=["import_export"])


@router.post("/import", response_model=dict)
async def import_file(
    file: UploadFile = File(...),
    upsert: bool = Query(False),
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_admin),
):
    content = await file.read()
    try:
        summary = await import_devices(content, file.filename or "upload", upsert, session)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return ok(summary)


@router.get("/export")
async def export_file(
    format: str = Query("csv", pattern="^(csv|xlsx|json|yaml)$"),
    session: AsyncSession = Depends(get_async_session),
    user=Depends(require_viewer),
):
    result = await session.execute(select(Device).order_by(Device.no))
    devices = result.scalars().all()

    if format == "csv":
        data = export_csv(devices)
        media_type = "text/csv"
        filename = "devices.csv"
    elif format == "xlsx":
        data = export_excel(devices)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = "devices.xlsx"
    elif format == "json":
        data = export_json(devices)
        media_type = "application/json"
        filename = "devices.json"
    else:
        data = export_yaml(devices)
        media_type = "text/yaml"
        filename = "devices.yaml"

    return Response(content=data, media_type=media_type, headers={"Content-Disposition": f"attachment; filename={filename}"})
