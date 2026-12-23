from pathlib import Path
from src.message.protocol import pack_msg, read_len, unpack_msg
from src.network.transfer_manager import TransferManager


def test_week1_flow(tmp_path: Path):
    src = tmp_path / "sample.bin"
    src.write_bytes(b"hello-p2p-" * 10000)

    tm = TransferManager(out_dir=tmp_path / "out", chunk_size=16384)
    msgs = list(tm.make_chunks(src))

    wire = pack_msg(msgs[0])
    n = read_len(wire[:4])
    assert unpack_msg(wire[4 : 4 + n])["type"] == "FILE_META"

    result = None
    for m in msgs:
        out = tm.receive_msg(m, peer="peer_a")
        if out is not None:
            result = out

    assert result["ok"] is True