#!/usr/bin/env python3
"""
Proxy fetcher + validator + pool.
Sources: many public lists. No API keys required.
Writes proxies.txt next to bot.py.
"""

import asyncio
import os
import re
import random
import time
from typing import List, Set, Tuple

import aiohttp

BASE = os.path.dirname(os.path.abspath(__file__))
PROXY_FILE = os.path.join(BASE, "proxies.txt")

# --- Public proxy list sources (raw, plain text, one proxy per line) -------
# Format used: one of  ip:port | ip:port:user:pass | scheme://ip:port
HTTP_SOURCES = [
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
    "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt",
    "https://raw.githubusercontent.com/roosterkid/openproxylist/main/HTTPS_RAW.txt",
    "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-http.txt",
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=10000&country=all&ssl=all&anonymity=all",
    "https://www.proxy-list.download/api/v1/get?type=http",
    "https://proxyspace.pro/http.txt",
]

SOCKS4_SOURCES = [
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks4.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks4.txt",
    "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-socks4.txt",
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=socks4&timeout=10000&country=all",
    "https://www.proxy-list.download/api/v1/get?type=socks4",
]

SOCKS5_SOURCES = [
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/socks5.txt",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/socks5.txt",
    "https://raw.githubusercontent.com/jetkai/proxy-list/main/online-proxies/txt/proxies-socks5.txt",
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=socks5&timeout=10000&country=all",
    "https://www.proxy-list.download/api/v1/get?type=socks5",
    "https://raw.githubusercontent.com/hookzof/socks5_list/master/proxy.txt",
]

LINE_RE = re.compile(r"^[\w\.\-]+:\d{1,5}(?::[^:]+:[^:]+)?$")

# ---------------------------------------------------------------------------
# Fetch raw text from all sources concurrently
# ---------------------------------------------------------------------------

async def _fetch(session: aiohttp.ClientSession, url: str, timeout: int = 12) -> str:
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
            if r.status != 200:
                return ""
            return await r.text(errors="ignore")
    except Exception:
        return ""

async def _fetch_all(urls: List[str]) -> Set[str]:
    out: Set[str] = set()
    async with aiohttp.ClientSession(
        headers={"User-Agent": "Mozilla/5.0 (proxy-fetcher/1.0)"}
    ) as session:
        results = await asyncio.gather(*(_fetch(session, u) for u in urls))
        for txt in results:
            for line in txt.splitlines():
                line = line.strip()
                if LINE_RE.match(line):
                    out.add(line)
    return out

# ---------------------------------------------------------------------------
# Async validation
# ---------------------------------------------------------------------------

async def _check_http(session: aiohttp.ClientSession, proxy: str, timeout: int = 6) -> bool:
    url = f"http://{proxy}" if not proxy.startswith("http") else proxy
    try:
        async with session.get(
            "http://httpbin.org/ip",
            proxy=url,
            timeout=aiohttp.ClientTimeout(total=timeout),
            allow_redirects=False,
        ) as r:
            return r.status == 200
    except Exception:
        return False

async def _check_socks5(session: aiohttp.ClientSession, proxy: str, timeout: int = 6) -> bool:
    # aiohttp supports socks5 via aiohttp_socks wrapper; use raw protocol check instead.
    host, port = proxy.split(":")[:2]
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, int(port)), timeout)
        w.write(b"\x05\x01\x00")   # SOCKS5 greeting
        await w.drain()
        resp = await asyncio.wait_for(r.read(2), timeout)
        w.close()
        try: await w.wait_closed()
        except Exception: pass
        return resp == b"\x05\x00"
    except Exception:
        return False

async def _check_socks4(session: aiohttp.ClientSession, proxy: str, timeout: int = 6) -> bool:
    host, port = proxy.split(":")[:2]
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, int(port)), timeout)
        # SOCKS4 connect req to 1.1.1.1:80
        req = b"\x04\x01\x00\x50\x01\x01\x01\x01\x00"
        w.write(req); await w.drain()
        resp = await asyncio.wait_for(r.read(8), timeout)
        w.close()
        try: await w.wait_closed()
        except Exception: pass
        return len(resp) >= 2 and resp[1] == 0x5A
    except Exception:
        return False

async def _validate_batch(proxies: List[str], kind: str, concurrency: int = 400) -> List[str]:
    sem = asyncio.Semaphore(concurrency)
    valid: List[str] = []
    async with aiohttp.ClientSession() as session:
        async def one(p: str):
            async with sem:
                if kind == "http":
                    ok = await _check_http(session, p)
                    if ok: valid.append(p)
                elif kind == "socks4":
                    if await _check_socks4(session, p): valid.append(p)
                else:
                    if await _check_socks5(session, p): valid.append(p)
        await asyncio.gather(*(one(p) for p in proxies))
    return valid

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def build_pool(min_per_kind: int = 25,
                     max_raw_per_kind: int = 4000,
                     write_file: bool = True) -> dict:
    """Fetch + validate proxies. Returns dict of counts."""
    t0 = time.time()
    raw_http  = await _fetch_all(HTTP_SOURCES)
    raw_s4    = await _fetch_all(SOCKS4_SOURCES)
    raw_s5    = await _fetch_all(SOCKS5_SOURCES)

    # Cap so validation isn't hours long
    raw_http = random.sample(list(raw_http), min(len(raw_http), max_raw_per_kind))
    raw_s4   = random.sample(list(raw_s4),   min(len(raw_s4),   max_raw_per_kind))
    raw_s5   = random.sample(list(raw_s5),   min(len(raw_s5),   max_raw_per_kind))

    v_http, v_s4, v_s5 = await asyncio.gather(
        _validate_batch(raw_http, "http"),
        _validate_batch(raw_s4,   "socks4"),
        _validate_batch(raw_s5,   "socks5"),
    )

    # Keep at least min_per_kind of each kind if we have them
    v_http = v_http[:max(min_per_kind, len(v_http))]
    v_s4   = v_s4[:max(min_per_kind, len(v_s4))]
    v_s5   = v_s5[:max(min_per_kind, len(v_s5))]

    lines: List[str] = []
    for p in v_http: lines.append(p)                       #  ip:port     (default = HTTP)
    for p in v_s4:   lines.append(f"{p}")                  #  ip:port  (socks4  — see note)
    for p in v_s5:   lines.append(f"{p}")                  #  ip:port  (socks5  — see note)

    if write_file:
        with open(PROXY_FILE, "w") as f:
            f.write("\n".join(lines) + "\n")

    return {
        "http": len(v_http),
        "socks4": len(v_s4),
        "socks5": len(v_s5),
        "total": len(lines),
        "elapsed": round(time.time() - t0, 1),
    }

def proxies_exist() -> bool:
    return os.path.exists(PROXY_FILE) and os.path.getsize(PROXY_FILE) > 0

def proxy_count() -> int:
    if not proxies_exist(): return 0
    with open(PROXY_FILE) as f:
        return sum(1 for l in f if l.strip())

def pick(n: int = 1) -> List[str]:
    if not proxies_exist(): return []
    with open(PROXY_FILE) as f:
        lines = [l.strip() for l in f if l.strip()]
    return random.sample(lines, min(n, len(lines)))

if __name__ == "__main__":
    r = asyncio.run(build_pool())
    print(r)