import hashlib
import json
import time
from pathlib import Path
from typing import Any

from app.config import CACHE_DIR


class SimpleDiskCache:
    """Lightweight JSON cache in memory + disk to conserve CMC API credits."""

    def __init__(self, cache_dir: Path = CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._mem: dict[str, tuple[float, Any]] = {}

    def _path_for(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
        return self.cache_dir / f"{digest}.json"

    def get(self, key: str, ttl_seconds: int) -> Any | None:
        now = time.time()
        mem_hit = self._mem.get(key)
        if mem_hit is not None:
            saved_at, payload = mem_hit
            if now - saved_at <= ttl_seconds:
                return payload

        path = self._path_for(key)
        if not path.exists():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            saved_at = float(raw.get("saved_at", 0))
            if now - saved_at <= ttl_seconds:
                payload = raw.get("payload")
                self._mem[key] = (saved_at, payload)
                return payload
        except (OSError, json.JSONDecodeError, ValueError):
            return None
        return None

    def set(self, key: str, payload: Any) -> None:
        now = time.time()
        self._mem[key] = (now, payload)
        path = self._path_for(key)
        try:
            path.write_text(
                json.dumps({"saved_at": now, "key": key, "payload": payload}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    def clear(self) -> int:
        self._mem.clear()
        removed = 0
        for item in self.cache_dir.glob("*.json"):
            try:
                item.unlink()
                removed += 1
            except OSError:
                pass
        return removed
