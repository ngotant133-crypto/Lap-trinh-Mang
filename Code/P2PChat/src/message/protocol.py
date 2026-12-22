import base64
import json
import struct

FMT = "!I"


def pack_msg(obj: dict) -> bytes:
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return struct.pack(FMT, len(raw)) + raw


def read_len(header: bytes) -> int:
    return struct.unpack(FMT, header)[0]


def unpack_msg(raw: bytes) -> dict:
    return json.loads(raw.decode("utf-8"))


def enc_b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def dec_b64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))