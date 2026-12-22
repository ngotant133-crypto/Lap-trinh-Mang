import base64
import hashlib
import math
import os
from pathlib import Path


class TransferManager:
    def __init__(self, out_dir: Path, chunk_size: int = 65536):
        self.out_dir = Path(out_dir)
        self.chunk_size = chunk_size
        self._sessions = {}

    def make_chunks(self, file_path: Path):
        p = Path(file_path)
        size = p.stat().st_size
        total = max(1, math.ceil(size / self.chunk_size))
        h = hashlib.sha256()

        yield {"type": "FILE_META", "name": p.name, "size": size, "total": total}

        with p.open("rb") as f:
            idx = 0
            while True:
                chunk = f.read(self.chunk_size)
                if not chunk:
                    break
                h.update(chunk)
                yield {
                    "type": "FILE_CHUNK",
                    "index": idx,
                    "data": base64.b64encode(chunk).decode("ascii"),
                }
                idx += 1

        yield {"type": "FILE_COMPLETE", "sha256": h.hexdigest()}

    def receive_msg(self, msg: dict, peer: str = "p1"):
        t = msg["type"]
        if t == "FILE_META":
            self.out_dir.mkdir(parents=True, exist_ok=True)
            name = os.path.basename(msg["name"])
            part = self.out_dir / f"{name}.part"
            self._sessions[peer] = {
                "part": part,
                "final": self.out_dir / name,
                "fp": part.open("wb"),
                "hash": hashlib.sha256(),
            }
        elif t == "FILE_CHUNK":
            s = self._sessions[peer]
            raw = base64.b64decode(msg["data"].encode("ascii"))
            s["fp"].write(raw)
            s["hash"].update(raw)
        elif t == "FILE_COMPLETE":
            s = self._sessions.pop(peer)
            s["fp"].close()
            ok = s["hash"].hexdigest() == msg["sha256"]
            if ok:
                s["part"].replace(s["final"])
            return {"ok": ok, "path": str(s["final"])}