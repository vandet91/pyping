import asyncio
import ipaddress
import socket
from app.models.ping_log import PingStatus
from app.services.ping_service import ping_ip

MAX_HOSTS = 1024
_CONCURRENCY = 100


def parse_network(cidr: str) -> list[str]:
    """Host addresses of a private IPv4 network. Raises ValueError with a readable reason."""
    try:
        network = ipaddress.ip_network(cidr.strip(), strict=False)
    except ValueError:
        raise ValueError("Enter a network like 192.168.1.0/24")
    if network.version != 4:
        raise ValueError("Only IPv4 networks can be scanned")
    if not network.is_private:
        raise ValueError("Only private networks can be scanned")
    if network.num_addresses > MAX_HOSTS:
        raise ValueError("Network is too large — use /22 or smaller")
    return [str(ip) for ip in network.hosts()]


def suggest_network() -> str:
    """The /24 this server sits in. Connecting a UDP socket sends nothing; it only picks the route."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        return str(ipaddress.ip_network(f"{ip}/24", strict=False))
    except OSError:
        return "192.168.1.0/24"


async def _hostname(ip: str) -> str | None:
    try:
        name, _, _ = await asyncio.wait_for(asyncio.to_thread(socket.gethostbyaddr, ip), timeout=3)
        return name
    except (OSError, asyncio.TimeoutError):
        return None


async def discover(cidr: str) -> list[dict]:
    """Ping every address once and return those that answer."""
    semaphore = asyncio.Semaphore(_CONCURRENCY)

    async def probe(ip: str) -> dict | None:
        async with semaphore:
            status, ms, _ = await ping_ip(ip, timeout_ms=800, retries=1)
            if status != PingStatus.online:
                return None
            return {"ip": ip, "response_ms": ms, "hostname": await _hostname(ip)}

    found = await asyncio.gather(*[probe(ip) for ip in parse_network(cidr)])
    return [f for f in found if f]
