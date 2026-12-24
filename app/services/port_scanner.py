import asyncio
import time
import logging
from typing import List, Dict

logger = logging.getLogger(__name__)

PORT_PRESETS: Dict[str, List[int]] = {
    "web": [80, 443, 8080, 8443],
    "db": [3306, 5432, 1433, 27017, 6379],
    "remote": [22, 23, 3389, 5900],
    "common": [
        21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445,
        465, 514, 587, 631, 993, 995, 1080, 1194, 1433, 1521, 1723,
        2049, 2082, 2083, 2086, 2087, 2095, 2096, 2181, 2222, 2375,
        3000, 3306, 3389, 3690, 4444, 4848, 5000, 5432, 5900, 5984,
        6379, 6443, 7001, 7443, 8000, 8008, 8080, 8443, 8888, 9000,
        9090, 9200, 9300, 9418, 9999, 10000, 11211, 27017, 27018,
        28017, 50000, 50030, 50070,
    ],
}

SERVICE_MAP: Dict[int, str] = {
    21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS",
    80: "HTTP", 110: "POP3", 143: "IMAP", 443: "HTTPS", 445: "SMB",
    465: "SMTPS", 587: "SMTP/TLS", 993: "IMAPS", 995: "POP3S",
    1433: "MSSQL", 1521: "Oracle", 3306: "MySQL", 3389: "RDP",
    5432: "PostgreSQL", 5900: "VNC", 6379: "Redis", 8080: "HTTP-Alt",
    8443: "HTTPS-Alt", 27017: "MongoDB",
}


def resolve_ports(port_spec: str, max_ports: int = 1000) -> List[int]:
    spec = port_spec.strip().lower()
    if spec in PORT_PRESETS:
        return PORT_PRESETS[spec][:max_ports]

    ports = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        start, _, end = part.partition("-")
        try:
            first, last = int(start), int(end or start)
        except ValueError:
            raise ValueError(f"'{part}' is not a port, a range like 80-100, or web/db/remote/common")
        if not 1 <= first <= last <= 65535:
            raise ValueError(f"'{part}' is not a valid port range (1-65535)")
        ports.update(range(first, last + 1))
    return sorted(ports)[:max_ports]


async def _scan_port(ip: str, port: int, timeout: float) -> dict:
    start = time.monotonic()
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout=timeout)
        elapsed = (time.monotonic() - start) * 1000
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return {"port": port, "state": "open", "service_name": SERVICE_MAP.get(port), "response_ms": round(elapsed, 2)}
    except (asyncio.TimeoutError, ConnectionRefusedError) as e:
        elapsed = (time.monotonic() - start) * 1000
        state = "closed" if isinstance(e, ConnectionRefusedError) else "timeout"
        return {"port": port, "state": state, "service_name": SERVICE_MAP.get(port), "response_ms": round(elapsed, 2)}
    except Exception:
        return {"port": port, "state": "filtered", "service_name": SERVICE_MAP.get(port), "response_ms": None}


async def scan_ports(ip: str, port_spec: str, timeout_s: float = 1.0, max_ports: int = 1000) -> List[dict]:
    ports = resolve_ports(port_spec, max_ports)
    semaphore = asyncio.Semaphore(100)

    async def bounded(port: int):
        async with semaphore:
            return await _scan_port(ip, port, timeout_s)

    results = await asyncio.gather(*[bounded(p) for p in ports])
    return list(results)
