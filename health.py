#!/usr/bin/env python3
"""
Target health checker.
- tcp_open(host, port)   → TCP connect
- http_probe(host, port) → GET /, measures latency + status code
Returns a dict: {up: bool, latency_ms: float, detail: str}
"""

import asyncio, time, statistics
import aiohttp
from config import HEALTH_TIMEOUT


async def _tcp_probe(host: str, port: int, timeout: float):
    t0 = time.perf_counter()
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        w.close()
        try: await w.wait_closed()
        except Exception: pass
        return True, (time.perf_counter() - t0) * 1000, ""
    except Exception as e:
        return False, 0.0, str(e)


async def _http_probe(host: str, port: int, timeout: float, session):
    t0 = time.perf_counter()
    url = f"http://{host}:{port}/"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout),
                               allow_redirects=False) as r:
            await r.read()  # body ignored, ensures connection actually worked
            lat = (time.perf_counter() - t0) * 1000
            return True, lat, f"HTTP {r.status}"
    except Exception as e:
        return False, 0.0, str(e)


async def check_target(host: str, port: int, timeout: float = HEALTH_TIMEOUT) -> dict:
    """TCP first (fast). If TCP is open, try HTTP to get a proper status."""
    tcp_ok, tcp_lat, tcp_err = await _tcp_probe(host, port, timeout)

    if not tcp_ok:
        return {"up": False, "latency_ms": 0.0,
                "detail": "TCP refused/timeout" + (f" ({tcp_err})" if tcp_err else "")}

    async with aiohttp.ClientSession() as session:
        http_ok, http_lat, http_detail = await _http_probe(host, port, timeout, session)

    # TCP open but HTTP failed → service may still be "up" (e.g. game port).
    # We mark it ALIVE but flag the HTTP problem.
    if http_ok:
        return {"up": True, "latency_ms": round(http_lat, 1), "detail": http_detail}
    return {"up": True, "latency_ms": round(tcp_lat, 1),
            "detail": f"TCP open, HTTP failed ({http_detail})"}


async def check_many(hosts, timeout=HEALTH_TIMEOUT):
    return await asyncio.gather(*(check_target(h, p, timeout) for h, p in hosts))