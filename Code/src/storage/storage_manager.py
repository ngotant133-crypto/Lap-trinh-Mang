"""Small JSON storage layer with crash-safe replacement of individual files."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


class StorageManager:
    """Read and atomically replace JSON documents under one data directory."""

    def __init__(self, data_dir: str | Path = "data") -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, name: str) -> Path:
        """Return a safe child path; names may not escape the data directory."""
        candidate = Path(name)
        if candidate.name != name or name in {"", ".", ".."}:
            raise ValueError("JSON document name must be a single filename")
        return self.data_dir / name

    def read_json(self, name: str, default: Any = None) -> Any:
        path = self.path_for(name)
        try:
            with path.open("r", encoding="utf-8") as stream:
                return json.load(stream)
        except FileNotFoundError:
            return default

    def write_json(self, name: str, value: Any) -> None:
        """Write into a sibling temp file, flush it, then replace the target."""
        destination = self.path_for(name)
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", dir=destination.parent,
                prefix=f".{destination.name}.", suffix=".tmp", delete=False,
            ) as stream:
                temp_path = Path(stream.name)
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_path, destination)
            temp_path = None
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink()
                except FileNotFoundError:
                    pass
