import csv
import json
import io
from typing import List
from app.models.device import Device


def _val(v) -> str:
    """Safely get string value from either an Enum or a plain string."""
    if v is None:
        return ""
    return v.value if hasattr(v, "value") else str(v)


def _device_rows(devices: List[Device]) -> List[dict]:
    return [
        {
            "No": d.no,
            "Name": d.name,
            "IP": d.ip,
            "Model": d.model or "",
            "Type": _val(d.device_type),
            "Location": d.location or "",
            "Status": _val(d.status),
            "Last Seen": str(d.last_seen) if d.last_seen else "",
            "Response MS": d.last_response_ms or "",
            "Notes": d.notes or "",
        }
        for d in devices
    ]


def export_csv(devices: List[Device]) -> bytes:
    rows = _device_rows(devices)
    if not rows:
        return b""
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


def export_excel(devices: List[Device]) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    rows = _device_rows(devices)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Devices"
    if rows:
        headers = list(rows[0].keys())
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        for row in rows:
            ws.append(list(row.values()))
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_json(devices: List[Device]) -> bytes:
    rows = _device_rows(devices)
    return json.dumps({"devices": rows}, ensure_ascii=False, indent=2).encode("utf-8")


def export_yaml(devices: List[Device]) -> bytes:
    import yaml
    rows = _device_rows(devices)
    return yaml.dump({"devices": rows}, allow_unicode=True, default_flow_style=False).encode("utf-8")
