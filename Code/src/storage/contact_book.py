"""Contact metadata stored as a compact JSON object indexed by peer ID."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .storage_manager import StorageManager


class ContactBook:
    def __init__(self, data_dir: str | Path = "data", filename: str = "contacts.json") -> None:
        self.storage = StorageManager(data_dir)
        self.filename = filename

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def all(self) -> dict[str, dict[str, Any]]:
        data = self.storage.read_json(self.filename, {})
        if not isinstance(data, dict):
            return {}
        return {str(peer_id): value for peer_id, value in data.items() if isinstance(value, dict)}

    def get(self, peer_id: str) -> dict[str, Any] | None:
        return self.all().get(peer_id)

    def upsert(self, peer_id: str, *, username: str | None = None,
               address: str | None = None, **metadata: Any) -> dict[str, Any]:
        if not peer_id or not isinstance(peer_id, str):
            raise ValueError("peer_id must be a non-empty string")
        contacts = self.all()
        record = contacts.get(peer_id, {"created_at": self._now()})
        if username is not None:
            record["username"] = username
        if address is not None:
            record["address"] = address
        record.update(metadata)
        record["updated_at"] = self._now()
        contacts[peer_id] = record
        self.storage.write_json(self.filename, contacts)
        return dict(record)

    def remove(self, peer_id: str) -> bool:
        contacts = self.all()
        if peer_id not in contacts:
            return False
        del contacts[peer_id]
        self.storage.write_json(self.filename, contacts)
        return True
