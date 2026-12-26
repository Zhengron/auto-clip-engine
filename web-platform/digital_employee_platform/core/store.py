from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


class JsonStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        for name in ["skills", "tasks"]:
            path = self.data_dir / f"{name}.json"
            if not path.exists():
                path.write_text("[]", encoding="utf-8")

    def list(self, collection: str) -> list[dict[str, Any]]:
        with self.lock:
            return self._read(collection)

    def get(self, collection: str, item_id: str) -> dict[str, Any] | None:
        with self.lock:
            for item in self._read(collection):
                if item.get("id") == item_id:
                    return item
            return None

    def insert(self, collection: str, item: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            items = self._read(collection)
            items.append(item)
            self._write(collection, items)
            return item

    def update(self, collection: str, item_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            items = self._read(collection)
            for index, item in enumerate(items):
                if item.get("id") == item_id:
                    updated = {**item, **changes}
                    items[index] = updated
                    self._write(collection, items)
                    return updated
            raise KeyError(f"{collection} item not found: {item_id}")

    def append_log(self, task_id: str, text: str) -> None:
        if not text:
            return
        with self.lock:
            items = self._read("tasks")
            for item in items:
                if item.get("id") == task_id:
                    logs = item.setdefault("logs", [])
                    logs.extend(line for line in text.splitlines() if line.strip())
                    item["logs"] = logs[-800:]
                    self._write("tasks", items)
                    return

    def _path(self, collection: str) -> Path:
        return self.data_dir / f"{collection}.json"

    def _read(self, collection: str) -> list[dict[str, Any]]:
        path = self._path(collection)
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return []
        return json.loads(text)

    def _write(self, collection: str, items: list[dict[str, Any]]) -> None:
        path = self._path(collection)
        path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
