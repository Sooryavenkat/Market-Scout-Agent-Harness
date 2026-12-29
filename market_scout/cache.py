import hashlib, json, time
from pathlib import Path
from typing import Protocol

class Cache(Protocol):
    async def get(self, key: str) -> dict | None: ...
    async def set(self, key: str, value: dict, ttl_s: int) -> None: ...

class NullCache:
    async def get(self, key): return None
    async def set(self, key, value, ttl_s): return None

class FileCache:
    """Record/replay of responses during development only (no real caching policy)."""
    def __init__(self, folder): self.dir = Path(folder); self.dir.mkdir(parents=True, exist_ok=True)
    def _p(self, key): return self.dir / (hashlib.sha1(key.encode()).hexdigest() + ".json")
    async def get(self, key):
        p = self._p(key)
        if not p.exists(): return None
        d = json.loads(p.read_text(encoding="utf-8"))
        return d["value"] if d["expires"] > time.time() else None
    async def set(self, key, value, ttl_s):
        self._p(key).write_text(json.dumps({"expires": time.time() + ttl_s, "value": value}, ensure_ascii=False), encoding="utf-8")
