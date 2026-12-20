#!/usr/bin/env python3
"""Persistent target book. JSON, one file next to bot.py."""
import json, os, uuid, time
from typing import List, Dict, Optional

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(BASE, "targets.json")

def _load() -> List[Dict]:
    if not os.path.exists(FILE):
        return []
    try:
        with open(FILE) as f:
            return json.load(f)
    except Exception:
        return []

def _save(items: List[Dict]) -> None:
    with open(FILE, "w") as f:
        json.dump(items, f, indent=2)

def list_targets() -> List[Dict]:       return _load()
def get(tid: str) -> Optional[Dict]:    return next((t for t in _load() if t["id"] == tid), None)

def add(name: str, host: str, port: int) -> Dict:
    items = _load()
    t = {"id": uuid.uuid4().hex[:8], "name": name,
         "host": host, "port": int(port), "added": int(time.time()),
         "status": None, "checked_at": None}
    items.append(t); _save(items); return t

def remove(tid: str) -> bool:
    items = _load(); kept = [t for t in items if t["id"] != tid]
    if len(kept) == len(items): return False
    _save(kept); return True

def update_status(tid: str, status: str, latency_ms: float) -> None:
    items = _load()
    for t in items:
        if t["id"] == tid:
            t["status"] = status
            t["latency_ms"] = latency_ms
            t["checked_at"] = int(time.time())
    _save(items) 