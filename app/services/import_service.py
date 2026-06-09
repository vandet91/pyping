import io
import csv
import json
import logging
from typing import Any, Dict, List, Tuple
import ipaddress

logger = logging.getLogger(__name__)

COLUMN_ALIASES = {
    "name": ["name", "device_name", "hostname"],
    "ip": ["ip", "ip_address", "address", "host"],
    "model": ["model", "device_model", "hardware"],
    "device_type": ["device_type", "type", "kind"],
    "location": ["location", "site", "place"],
    "notes": ["notes", "note", "comment", "description"],
    "is_exception": ["is_exception", "exception", "always_check"],
}


def _normalize_headers(headers: List[str]) -> Dict[str, str]:
    mapping = {}
    for h in headers:
        lh = h.strip().lower()
        for field, aliases in COLUMN_ALIASES.items():
            if lh in aliases:
                mapping[h] = field
                break
    return mapping


def _validate_row(row: Dict[str, Any]) -> Tuple[bool, str]:
    if not row.get("name"):
        return False, "Missing name"
    ip = row.get("ip", "")
    try:
        ipaddress.ip_address(str(ip).strip())
    except ValueError:
        return False, f"Invalid IP: {ip}"
    return True, ""


def _coerce_row(raw: Dict[str, str], mapping: Dict[str, str]) -> Dict[str, Any]:
    row: Dict[str, Any] = {}
    for orig, field in mapping.items():
        val = raw.get(orig, "").strip()
        if field == "is_exception":
            row[field] = val.lower() in ("true", "1", "yes")
        else:
            row[field] = val if val else None
    return row


async def parse_csv(content: bytes) -> List[Dict[str, Any]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames or []
    mapping = _normalize_headers(list(headers))
    return [_coerce_row(dict(row), mapping) for row in reader]


async def parse_excel(content: bytes) -> List[Dict[str, Any]]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(h) if h is not None else "" for h in rows[0]]
    mapping = _normalize_headers(headers)
    result = []
    for row_vals in rows[1:]:
        raw = {h: str(v) if v is not None else "" for h, v in zip(headers, row_vals)}
        result.append(_coerce_row(raw, mapping))
    return result


async def parse_json(content: bytes) -> List[Dict[str, Any]]:
    data = json.loads(content.decode())
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "devices" in data:
        return data["devices"]
    return []


async def parse_yaml(content: bytes) -> List[Dict[str, Any]]:
    import yaml
    data = yaml.safe_load(content.decode())
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "devices" in data:
        return data["devices"]
    return []


async def parse_docx(content: bytes) -> List[Dict[str, Any]]:
    import docx
    doc = docx.Document(io.BytesIO(content))
    if not doc.tables:
        return []
    table = doc.tables[0]
    headers = [cell.text.strip() for cell in table.rows[0].cells]
    mapping = _normalize_headers(headers)
    result = []
    for row in table.rows[1:]:
        raw = {h: cell.text.strip() for h, cell in zip(headers, row.cells)}
        result.append(_coerce_row(raw, mapping))
    return result


async def import_devices(content: bytes, filename: str, upsert: bool, session) -> Dict[str, Any]:
    from sqlalchemy import select
    from app.models.device import Device

    ext = filename.rsplit(".", 1)[-1].lower()
    parsers = {"csv": parse_csv, "xlsx": parse_excel, "json": parse_json, "yaml": parse_yaml, "yml": parse_yaml, "docx": parse_docx}
    parser = parsers.get(ext)
    if not parser:
        return {"imported": 0, "skipped": 0, "errors": [{"row": 0, "reason": f"Unsupported format: {ext}"}]}

    rows = await parser(content)
    imported = skipped = 0
    errors = []

    result = await session.execute(select(Device).order_by(Device.no.desc()).limit(1))
    last = result.scalar_one_or_none()
    next_no = (last.no + 1) if last else 1

    for i, row in enumerate(rows, 1):
        valid, reason = _validate_row(row)
        if not valid:
            errors.append({"row": i, "reason": reason})
            skipped += 1
            continue

        existing_result = await session.execute(
            select(Device).where((Device.name == row["name"]) | (Device.ip == row["ip"]))
        )
        existing = existing_result.scalar_one_or_none()

        if existing and upsert:
            for k, v in row.items():
                if v is not None and hasattr(existing, k):
                    setattr(existing, k, v)
            imported += 1
        elif existing:
            errors.append({"row": i, "reason": f"Duplicate name/IP: {row['name']} / {row['ip']}"})
            skipped += 1
        else:
            device = Device(no=next_no, **{k: v for k, v in row.items() if hasattr(Device, k) and v is not None})
            if not device.name:
                skipped += 1
                continue
            session.add(device)
            next_no += 1
            imported += 1

    await session.commit()
    return {"imported": imported, "skipped": skipped, "errors": errors}
