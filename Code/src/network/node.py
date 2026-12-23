

import base64
import hashlib
import json
import logging
import os
import socket
import sqlite3
import threading
import time
from datetime import datetime, timezone

try:
    import customtkinter as ctk
except ImportError:
    ctk = None

from security.crypto import CryptoHandler
from security.jwt_handler import JWTHandler
from security.rsa_utils import RSAUtils
from identity.identity_manager import IdentityManager, generate_peer_id, generate_fingerprint
from message.protocol import PacketType, ProtocolHandler
from network.discovery import DiscoveryService
from trust.tofu_engine import TOFUEngine
from config import (
    SOCKET_TIMEOUT,
    DEFAULT_LISTEN_PORT,
    MAX_PACKET_SIZE,
    PROTOCOL_VERSION,
    PEER_TIMEOUT,
)

logger = logging.getLogger(__name__)

# ---------------------------- Hang so ----------------------------------

HANDSHAKE_TIMEOUT = 10      # sau 10s ma chua bat tay + xac thuc xong thi ngat ket noi
RECV_TIMEOUT = 45           # 45s khong nhan duoc gi thi coi nhu peer da chet
PING_INTERVAL = 15          # cu 15s gui ping 1 lan (phai nho hon RECV_TIMEOUT)

CONNECT_TRIES = 3           # so lan thu ket noi
CONNECT_FIRST_DELAY = 1     # cho 1s roi 2s giua cac lan thu

RATE_WINDOW = 1.0           # trong 1 giay ...
RATE_MAX = 30               # ... moi peer chi duoc gui toi da 30 tin

MAX_MESSAGE_AGE = 300       # tin nhan cu hon 5 phut thi bo
MAX_SEEN_IDS = 4096         # nho toi da 4096 id tin nhan gan nhat (chong gui lai)

# Lenh dieu khien = CTL_PREFIX + chuoi JSON. Ky tu NUL khong the go tu ban phim.
CTL_PREFIX = "\x00CTL:"

RECONNECT_DELAYS = (3, 10, 30)   # tu noi lai sau 3s, 10s, 30s (toi da 3 lan)

REKEY_ENABLED = True
REKEY_INTERVAL = 600        # doi khoa phien sau 10 phut ...
REKEY_AFTER_MSGS = 500      # ... hoac sau 500 goi gui di
FILE_QUIET_SECS = 30        # dang truyen file (30s gan day) thi khong doi khoa
REKEY_GRACE = 10            # sau khi doi khoa van giu khoa cu 10s de giai ma cac goi dang tren duong

QUEUE_MAX_AGE = 86400       # tin trong hang doi qua 24h thi bo
QUEUE_MAX_PER_PEER = 100    # toi da 100 tin cho moi peer offline
TYPING_MIN_GAP = 2          # goi "dang nhap" toi da 2s mot lan cho moi peer

PEX_MAX_SHARE = 20          # moi lan chia se toi da 20 peer
PEX_MAX_KEEP = 50           # goi y giu lai toi da 50 peer
PEX_WAIT = 30               # chi nhan danh sach trong 30s sau khi minh hoi

GROUP_MAX_MEMBERS = 50
HISTORY_LIMIT = 100

# Truyen file
RATE_MAX_FILE = 1000        # dang truyen file thi cho phep toi 1000 goi/giay (moi manh la 1 goi)
FILE_RATE_WINDOW = 5        # coi la "dang truyen file" neu co goi file trong 5s gan day
MAX_FILE_SIZE = 100 * 1024 * 1024   # toi da 100 MB moi file
MAX_TRANSFERS = 5           # toi da 5 lan truyen file cung luc
FILE_OFFER_TIMEOUT = 30     # cho ben kia dong y nhan file toi da 30s
FILE_ACK_TIMEOUT = 15       # moi manh phai duoc xac nhan trong 15s
# Kich thuoc 1 manh: sau khi base64 + JSON + ma hoa van phai nho hon MAX_PACKET_SIZE
FILE_CHUNK_SIZE = min(16384, max(512, (MAX_PACKET_SIZE - 2048) * 3 // 8))


def _valid_ipv4(ip):
    """True neu ip la IPv4 dang a.b.c.d hop le (cung logic voi validate_ip trong
    validation.py, viet lai o day de node.py khong phu thuoc vao vi tri file do)."""
    if not isinstance(ip, str):
        return False
    if ip == "0.0.0.0" or ip == "255.255.255.255":
        return False
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    for part in parts:
        if part == "" or len(part) > 3:
            return False
        for ch in part:
            if ch < "0" or ch > "9":
                return False
        if int(part) > 255:
            return False
    return True


# ======================================================================
# Luu tru: lich su chat, hang doi tin offline, nhom (SQLite)
# ======================================================================

class HistoryStore:
    """Mot file SQLite chua 4 bang: messages, outbox, groups, group_members.
    Cac thread khac nhau cung dung nen moi cau lenh deu phai lay self.lock."""

    def __init__(self, path):
        self.lock = threading.Lock()
        try:
            self.db = sqlite3.connect(path, check_same_thread=False)
            self._create_tables()
        except sqlite3.Error as exc:
            # Khong mo duoc file (vd thu muc chi doc) thi dung tam bo nho, van chat duoc
            logger.warning("[HISTORY] Cannot open %s (%s), using memory only", path, exc)
            self.db = sqlite3.connect(":memory:", check_same_thread=False)
            self._create_tables()

    def _create_tables(self):
        with self.lock:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS messages ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " peer_id TEXT, group_id TEXT, direction TEXT, sender TEXT,"
                " content TEXT, ts REAL, message_id TEXT, status TEXT)")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS outbox ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " peer_id TEXT, content TEXT, ts REAL, msg_row INTEGER)")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS groups ("
                " group_id TEXT PRIMARY KEY, name TEXT)")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS group_members ("
                " group_id TEXT, peer_id TEXT, username TEXT)")
            self.db.commit()

    def _run(self, sql, params=()):
        """Chay 1 cau lenh ghi, tra ve id dong vua them (hoac None neu loi)."""
        with self.lock:
            try:
                cur = self.db.execute(sql, params)
                self.db.commit()
                return cur.lastrowid
            except sqlite3.Error as exc:
                logger.warning("[HISTORY] SQL error: %s", exc)
                return None

    def _query(self, sql, params=()):
        """Chay 1 cau lenh doc, tra ve danh sach dong."""
        with self.lock:
            try:
                return self.db.execute(sql, params).fetchall()
            except sqlite3.Error as exc:
                logger.warning("[HISTORY] SQL error: %s", exc)
                return []

    # --- tin nhan ---

    def add_message(self, peer_id, group_id, direction, sender, content, ts, message_id, status):
        return self._run(
            "INSERT INTO messages (peer_id, group_id, direction, sender, content, ts,"
            " message_id, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (peer_id, group_id, direction, sender, content, ts, message_id, status))

    def update_row(self, row_id, status=None, message_id=None):
        if status is not None:
            self._run("UPDATE messages SET status=? WHERE id=?", (status, row_id))
        if message_id is not None:
            self._run("UPDATE messages SET message_id=? WHERE id=?", (message_id, row_id))

    def set_status(self, message_id, status, peer_id):
        """Doi trang thai tin minh da gui (chi tin gui di cho dung peer_id do)."""
        self._run("UPDATE messages SET status=? WHERE message_id=? AND peer_id=?"
                  " AND direction='out'", (status, message_id, peer_id))

    def get_messages(self, peer_id=None, group_id=None, limit=HISTORY_LIMIT):
        """Tra ve toi da `limit` tin gan nhat (cu truoc, moi sau)."""
        columns = "id, peer_id, direction, sender, content, ts, status, group_id"
        if group_id is not None:
            rows = self._query("SELECT " + columns + " FROM messages WHERE group_id=?"
                               " ORDER BY id DESC LIMIT ?", (group_id, limit))
        elif peer_id is not None:
            rows = self._query("SELECT " + columns + " FROM messages WHERE peer_id=?"
                               " AND group_id IS NULL ORDER BY id DESC LIMIT ?",
                               (peer_id, limit))
        else:
            return []

        rows.reverse()
        result = []
        for row in rows:
            result.append({
                "id": row[0], "peer_id": row[1], "direction": row[2], "sender": row[3],
                "content": row[4], "ts": row[5], "status": row[6], "group_id": row[7],
            })
        return result

    # --- hang doi tin offline ---

    def add_outbox(self, peer_id, content, ts, msg_row):
        """Them vao hang doi. Tra ve None neu hang doi cua peer da day."""
        rows = self._query("SELECT COUNT(*) FROM outbox WHERE peer_id=?", (peer_id,))
        if len(rows) > 0 and rows[0][0] >= QUEUE_MAX_PER_PEER:
            return None
        return self._run("INSERT INTO outbox (peer_id, content, ts, msg_row) VALUES (?, ?, ?, ?)",
                         (peer_id, content, ts, msg_row))

    def get_outbox(self, peer_id):
        return self._query("SELECT id, content, ts, msg_row FROM outbox WHERE peer_id=?"
                           " ORDER BY id", (peer_id,))

    def delete_outbox(self, row_id):
        self._run("DELETE FROM outbox WHERE id=?", (row_id,))

    def peers_with_outbox(self):
        rows = self._query("SELECT DISTINCT peer_id FROM outbox")
        return [row[0] for row in rows]

    # --- nhom ---

    def save_group(self, group_id, name, members):
        """Luu nhom va danh sach thanh vien (members: peer_id -> username)."""
        with self.lock:
            try:
                self.db.execute("INSERT OR REPLACE INTO groups (group_id, name) VALUES (?, ?)",
                                (group_id, name))
                self.db.execute("DELETE FROM group_members WHERE group_id=?", (group_id,))
                for pid, uname in members.items():
                    self.db.execute("INSERT INTO group_members (group_id, peer_id, username)"
                                    " VALUES (?, ?, ?)", (group_id, pid, uname))
                self.db.commit()
            except sqlite3.Error as exc:
                logger.warning("[HISTORY] Save group error: %s", exc)

    def get_groups(self):
        """Tra ve {group_id: {"name": ..., "members": {peer_id: username}}}."""
        groups = {}
        for group_id, name in self._query("SELECT group_id, name FROM groups"):
            groups[group_id] = {"name": name, "members": {}}
        for group_id, pid, uname in self._query(
                "SELECT group_id, peer_id, username FROM group_members"):
            if group_id in groups:
                groups[group_id]["members"][pid] = uname
        return groups

    def close(self):
        with self.lock:
            try:
                self.db.close()
            except sqlite3.Error:
                pass


# ======================================================================
# Node
# ======================================================================

class P2PNode:
    """Mot node P2P: nhan va tao ket noi TCP, quan ly phien, gui/nhan tin nhan.

    - peers va peer_sessions co khoa la "IP:PORT" cua ket noi TCP.
    - discovered_peers co khoa la peer_id (tim thay qua UDP broadcast).
    - Trang thai phien: pending -> (verifying, chi ben chu dong) -> active
    """

    def __init__(self, host="0.0.0.0", port=DEFAULT_LISTEN_PORT, username="Anonymous", *,
                 ui_root=None,
                 on_peer_discovered=None, on_message_received=None,
                 on_transfer_progress=None, on_transfer_complete=None,
                 on_trust_required=None, on_error=None,
                 on_connected=None, on_disconnect=None,
                 history_file=None, download_dir=None):
        self.host = host
        self.port = port
        self.username = username

        # Cua so customtkinter (CTk / CTkBaseClass) de day callback ve main thread an toan
        self._ui_root = None
        if ui_root is not None:
            self.set_ui_root(ui_root)

        # 6 callback theo interface da chot voi ChatController (xem docstring dau file).
        # Neu da gan ui_root (customtkinter), chung tu dong chay tren UI main thread.
        self.on_peer_discovered = on_peer_discovered
        self.on_message_received = on_message_received
        self.on_transfer_progress = on_transfer_progress
        self.on_transfer_complete = on_transfer_complete
        self.on_trust_required = on_trust_required
        self.on_error = on_error
        # Callback phu (khong bat buoc):
        #   on_connected(peer_id, tcp_addr)   phien vua active
        #   on_disconnect(tcp_addr)           phien vua dong
        #   on_transfer_started(transfer_id, peer_id, ten_file, kich_thuoc, "in"/"out")
        self.on_connected = on_connected
        self.on_disconnect = on_disconnect
        self.on_transfer_started = None
        # Cac callback tuy chon khac, gan sau khi tao node:
        #   on_typing(peer_id)
        #   on_message_status(peer_id, message_id, status)      status = "delivered"
        #   on_group_message(group_id, peer_id, ten_nguoi_gui, noi_dung)
        #   on_group_update(group_id)                           co nhom moi / nhom doi
        #   on_suggested_peers(danh_sach_goi_y)
        self.on_typing = None
        self.on_message_status = None
        self.on_group_message = None
        self.on_group_update = None
        self.on_suggested_peers = None
        # TransferManager se gan sau (neu truyen luc khoi tao se bi import vong)
        self.on_file_packet = None

        self.server_socket = None

        # Cac phien dang co. Khoa la "IP:PORT"
        self.peers_lock = threading.RLock()
        self.peers = {}             # tcp_addr -> socket
        self.peer_sessions = {}     # tcp_addr -> dict thong tin phien
        self._fallback_send_lock = threading.Lock()

        self.protocol_handler = ProtocolHandler()

        # Chay nhieu ban tren 1 may (python main.py, python main.py 1000, ...)
        # thi moi cong dung file rieng de khong de len nhau.
        if port == DEFAULT_LISTEN_PORT:
            suffix = ""
        else:
            suffix = "_" + str(port)

        self.identity_manager = IdentityManager(profile="identity" + suffix)
        self.identity_manager.load_identity()
        self.private_key = self.identity_manager.get_private_key()
        self.public_key = self.identity_manager.get_public_key()
        self.my_id = self.identity_manager.get_peer_id()

        self.tofu = TOFUEngine(profile="known_peers" + suffix)

        # Lich su chat + hang doi offline + nhom
        if history_file is None:
            history_file = "chat_history" + suffix + ".db"
        self.history = HistoryStore(history_file)
        self.groups_lock = threading.Lock()
        self.groups = self.history.get_groups()

        # Truyen file: file nhan ve nam trong download_dir
        if download_dir is None:
            download_dir = "downloads" + suffix
        self.download_dir = download_dir
        self.transfers = {}             # transfer_id -> dict thong tin (chi gom cac lan dang chay)
        self.transfers_lock = threading.Lock()

        # (peer_id, fingerprint, state) da hoi nguoi dung roi, khong hoi lai
        self.trust_prompted = set()

        # Chong gui lai tin cu (replay): nho id cac tin da nhan, cu nhat o dau danh sach
        self.seen_ids = []
        self._seen_lock = threading.Lock()

        # Gioi han toc do: tcp_addr -> danh sach thoi diem cac tin gan day
        self.msg_times = {}
        self._msg_rate_lock = threading.Lock()

        # Danh sach peer tim thay qua UDP. Khoa la peer_id
        self.discovery_lock = threading.RLock()
        self.discovered_peers = {}

        # Cac tap / dict nho dung chung, bao ve bang _misc_lock
        self._misc_lock = threading.Lock()
        self.connecting = set()         # peer_id dang duoc tu dong ket noi
        self.reconnecting = set()       # "ip:port" dang trong qua trinh noi lai
        self.flushing = set()           # peer_id dang duoc day hang doi
        self.pex_waiting = {}           # tcp_addr -> luc minh hoi danh sach peer
        self.suggested_peers = {}       # "ip:port" -> thong tin peer duoc goi y
        self.last_typing_sent = {}      # peer_id -> luc gui "dang nhap" gan nhat

        self.discovery = DiscoveryService(
            username=self.username,
            listen_port=self.port,
            peer_id=self.my_id,
            fingerprint=self.identity_manager.get_fingerprint(),
            public_key_pem=self.identity_manager.public_key_pem,
            private_key_pem=self.identity_manager.private_key_pem,
        )
        self.discovery.on_peer_found = self._handle_discovered_peer

        self.receive_threads = []
        self.expiration_thread = None
        self.is_running = False

    def set_ui_root(self, ui_root):
        """Gan cua so/widget customtkinter (vd ctk.CTk()) de moi callback chay an toan
        tren main thread cua UI. Truyen None de go gan."""
        if ui_root is None:
            self._ui_root = None
            return
        if ctk is not None and isinstance(ui_root, (ctk.CTk, ctk.CTkBaseClass)):
            self._ui_root = ui_root
            return
        if hasattr(ui_root, "after") and callable(ui_root.after):
            self._ui_root = ui_root
            return
        raise TypeError("ui_root phai la cua so/widget customtkinter (hoac object co ham after())")

    # ------------------------------------------------------------------
    # Bat / tat server
    # ------------------------------------------------------------------

    def start_server(self):
        """Mo cong TCP, bat discovery, chay cac thread nen."""
        if self.is_running:
            return

        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.settimeout(SOCKET_TIMEOUT)
        self.server_socket.bind((self.host, self.port))
        self.server_socket.listen(10)
        self.is_running = True

        self.discovery.start()

        self.expiration_thread = self._run_in_thread(
            self._cleanup_expired_peers, "DiscoveryExpiration")
        self._run_in_thread(self._send_heartbeats, "Heartbeat")
        self._run_in_thread(self._accept_connections, "AcceptThread")

        logger.info("[NODE] Listening on %s:%d as %s", self.host, self.port, self.my_id[:12])

    def stop_server(self):
        """Bao tam biet, dong tat ca ket noi va tat discovery."""
        self.is_running = False     # dat truoc de khong kich hoat tu noi lai

        for transfer_id in list(self.transfers):    # huy cac lan truyen file dang do
            self._finish_transfer(transfer_id, False, "")

        # Bao cho cac peer biet la minh chu dong tat (de ho khong tu noi lai)
        with self.peers_lock:
            active = [a for a, s in self.peer_sessions.items() if s["state"] == "active"]
        for addr in active:
            self._send_control(addr, {"op": "bye"})

        self.discovery.stop()

        with self.peers_lock:
            for sock in self.peers.values():
                try:
                    sock.close()
                except OSError:
                    pass
            self.peers.clear()
            self.peer_sessions.clear()

        if self.server_socket is not None:
            try:
                self.server_socket.close()
            except OSError:
                pass
            self.server_socket = None

        for t in self.receive_threads:
            t.join(timeout=1)
        self.receive_threads.clear()

        self.history.close()
        logger.info("[NODE] Server stopped")

    # ------------------------------------------------------------------
    # Cac ham ChatController goi xuong (xem docstring dau file)
    # ------------------------------------------------------------------

    def start(self):
        """Bat node. Tra ve True neu duoc; that bai (vd cong dang bi dung) thi goi
        on_error va tra ve False."""
        if self.is_running:
            return True
        try:
            self.start_server()
            return True
        except OSError as exc:
            logger.error("[NODE] Cannot start: %s", exc)
            self.is_running = False
            if self.server_socket is not None:
                try:
                    self.server_socket.close()
                except OSError:
                    pass
                self.server_socket = None
            self._report_error(f"Không mở được cổng {self.port}: {exc}")
            return False

    def stop(self):
        """Tat node: ngat het ket noi, huy cac lan truyen file."""
        self.stop_server()

    def connect(self, ip, port):
        """Ket noi toi ip:port (chay nen, khong chan thread goi). Ket qua bao qua
        on_peer_discovered (connected=True) hoac on_error.
        Tra ve False neu ip/port khong hop le."""
        if isinstance(ip, str):
            ip = ip.strip()
            if ip.lower() == "localhost":
                ip = "127.0.0.1"
        try:
            port = int(port)
        except (TypeError, ValueError):
            port = 0
        if not _valid_ipv4(ip) or not 1 <= port <= 65535:
            self._report_error("Địa chỉ IP hoặc cổng không hợp lệ")
            return False

        self._run_in_thread(self._connect_worker, "Connect", args=(ip, port))
        return True

    def _connect_worker(self, ip, port):
        if not self.connect_to_peer(ip, port):
            self._report_error(f"Không kết nối được tới {ip}:{port} (hoặc đã kết nối rồi)")

    def disconnect(self, peer_id):
        """Chu dong ngat ket noi voi peer_id. Tra ve False neu khong co ket noi nao."""
        return self.disconnect_peer(peer_id)

    def get_local_peer_id(self):
        return self.my_id

    def get_local_fingerprint(self):
        return self.identity_manager.get_fingerprint()

    def get_peers(self):
        """Danh sach peer_info (dict) cua tat ca peer da biet, dung de ve giao dien luc dau."""
        with self.discovery_lock:
            return [self._public_info(info) for info in self.discovered_peers.values()]

    def _run_in_thread(self, target, name, args=()):
        """Tao va chay 1 daemon thread, tra ve thread do."""
        t = threading.Thread(target=target, args=args, name=name, daemon=True)
        t.start()
        return t

    def _sleep_while_running(self, seconds):
        """Ngu `seconds` giay nhung thoat som neu node bi tat. False neu node da tat."""
        waited = 0.0
        while waited < seconds:
            if not self.is_running:
                return False
            time.sleep(0.2)
            waited += 0.2
        return self.is_running

    # ------------------------------------------------------------------
    # Ket noi toi peer khac
    # ------------------------------------------------------------------

    def _dial_with_retry(self, host, port):
        """Thu connect toi host:port toi da CONNECT_TRIES lan, moi lan that bai
        thi doi lau gap doi lan truoc (1s, 2s). Tra ve socket hoac None."""
        loi_cuoi = None

        for lan in range(CONNECT_TRIES):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(10)
            try:
                sock.connect((host, port))
                return sock
            except OSError as exc:
                loi_cuoi = exc
                sock.close()

            if lan < CONNECT_TRIES - 1:
                delay = CONNECT_FIRST_DELAY * (2 ** lan)
                logger.warning("[NODE] Connect %s:%d failed (%s), retry in %ds",
                               host, port, loi_cuoi, delay)
                time.sleep(delay)

        logger.error("[NODE] Cannot connect to %s:%d after %d tries: %s",
                     host, port, CONNECT_TRIES, loi_cuoi)
        return None

    def connect_to_peer(self, host, port):
        """Chu dong ket noi toi host:port roi bat dau handshake.
        Tra ve False neu da ket noi roi hoac ket noi that bai."""
        tcp_addr = f"{host}:{port}"

        # Truong hop 1: dia chi nay da co ket noi
        with self.peers_lock:
            if tcp_addr in self.peers:
                return False

        # Truong hop 2: cung peer do nhung dang ket noi qua cong khac
        # (vi du ho ket noi toi minh bang cong tam thoi)
        peer_id = self._find_peer_id_by_address(tcp_addr)
        if peer_id is not None and self._has_active_session(peer_id):
            logger.info("[NODE] Already have active session with %s", peer_id[:12])
            return False

        sock = self._dial_with_retry(host, port)
        if sock is None:
            return False

        try:
            sock.settimeout(RECV_TIMEOUT)

            if not self._register_peer(tcp_addr, sock, True):
                sock.close()
                return False

            if not self._send_handshake(sock):
                self._remove_peer(sock)
                return False

            self._start_receive_thread(tcp_addr, sock)
            self._schedule_handshake_timeout(tcp_addr)
            return True
        except OSError as exc:
            logger.error("[NODE] Setup after connect failed %s: %s", tcp_addr, exc)
            self._remove_peer(sock)
            return False

    def _find_peer_id_by_address(self, tcp_addr):
        """Tim peer_id trong discovered_peers co dia chi (ip:port) trung tcp_addr."""
        with self.discovery_lock:
            for peer_id, info in self.discovered_peers.items():
                if f"{info.get('ip')}:{info.get('port')}" == tcp_addr:
                    return peer_id
        return None

    def _has_active_session(self, peer_id):
        """True neu dang co phien 'active' voi peer_id nay."""
        return self._find_active_addr(peer_id) is not None

    def _find_active_addr(self, peer_id):
        """Tra ve tcp_addr cua phien active voi peer_id, hoac None."""
        if not peer_id:
            return None
        with self.peers_lock:
            for addr, sess in self.peer_sessions.items():
                if sess.get("peer_id") == peer_id and sess.get("state") == "active":
                    return addr
        return None

    def _connect_in_background(self, peer_id):
        """Co tin dang cho peer_id: neu thay peer dang online thi tu ket noi toi ho."""
        with self.discovery_lock:
            info = self.discovered_peers.get(peer_id)
            info = dict(info) if info is not None else None
        if info is None or info.get("status") != "online":
            return
        if self.tofu.is_blocked(peer_id):
            return

        with self._misc_lock:
            if peer_id in self.connecting:
                return
            self.connecting.add(peer_id)
        self._run_in_thread(self._auto_connect_worker, "AutoConnect",
                            args=(peer_id, info["ip"], info["port"]))

    def _auto_connect_worker(self, peer_id, ip, port):
        try:
            if not self._has_active_session(peer_id):
                self.connect_to_peer(ip, port)
        finally:
            with self._misc_lock:
                self.connecting.discard(peer_id)

    # ------------------------------------------------------------------
    # Gui noi dung (nen tang cho tin nhan, lenh dieu khien, nhom, ...)
    # ------------------------------------------------------------------

    def _too_big(self, content):
        """Uoc luong don gian: noi dung sau khi ma hoa + dong goi co vuot gioi han khong."""
        return len(content.encode("utf-8")) * 2 + 1024 > MAX_PACKET_SIZE

    def _send_content(self, tcp_addr, content):
        """Gui 1 chuoi (tin chat hoac lenh dieu khien) trong goi MESSAGE da ma hoa.
        Tra ve message_id neu gui duoc, None neu khong.

        Moi phien co 1 send_lock: nhieu thread cung gui (GUI, heartbeat, tra loi ack...)
        thi cac goi khong bi tron lan, va khoa phien khong doi giua luc dang ma hoa."""
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            sock = self.peers.get(tcp_addr)
        if session is None or sock is None or session["state"] != "active":
            return None
        if self._too_big(content):
            logger.warning("[NODE] Content too large for %s", tcp_addr)
            return None

        lock = session.get("send_lock") or self._fallback_send_lock
        try:
            with lock:
                packet = self.protocol_handler.create_packet(
                    PacketType.MESSAGE, self.username, content, crypto=session.get("crypto"))
                data = self.protocol_handler.serialize(packet)
                if len(data) > MAX_PACKET_SIZE:
                    logger.warning("[NODE] Packet too large (%d > %d) for %s",
                                   len(data), MAX_PACKET_SIZE, tcp_addr)
                    return None
                sock.sendall(data)
                session["sent_count"] = session.get("sent_count", 0) + 1
            return packet.get("message_id") or "?"
        except OSError as exc:
            logger.error("[NODE] Send failed: %s", exc)
            self._remove_peer(sock)
            return None

    def _send_control(self, tcp_addr, payload):
        """Gui 1 lenh dieu khien (dict) toi phien tcp_addr."""
        return self._send_content(tcp_addr, CTL_PREFIX + json.dumps(payload))

    # ------------------------------------------------------------------
    # Gui tin nhan
    # ------------------------------------------------------------------

    def send_message_id(self, message, tcp_addr):
        """Gui tin chat toi phien tcp_addr ("IP:PORT"). Tra ve message_id hoac None.
        GUI dung message_id nay de doi chieu voi callback on_message_status."""
        message = message.replace("\x00", "")   # khong cho tin chat gia lenh dieu khien

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            peer_id = session.get("peer_id") if session else None

        message_id = self._send_content(tcp_addr, message)
        if message_id is None:
            logger.warning("[NODE] Cannot send to %s", tcp_addr)
            return None

        self.history.add_message(peer_id or "", None, "out", self.username, message,
                                 time.time(), message_id, "sent")
        return message_id

    def send_to_addr(self, message, tcp_addr):
        """Gui tin chat toi phien tcp_addr ("IP:PORT"). Tra ve True/False."""
        return self.send_message_id(message, tcp_addr) is not None

    def send_message(self, peer_id, text):
        """Gui tin chat toi peer_id. Peer dang offline thi xep hang, tu gui khi ho online.
        Tra ve True neu da gui hoac da xep hang; False (kem on_error) neu khong gui duoc."""
        if not isinstance(text, str) or text == "":
            return False

        status, _ = self.send_to_peer(peer_id, text)
        if status == "sent" or status == "queued":
            return True
        if status == "blocked":
            self._report_error("Người này đang bị chặn")
        else:
            self._report_error("Không gửi được tin nhắn (quá dài hoặc hàng đợi đã đầy)")
        return False

    def send_to_peer(self, peer_id, message):
        """Gui tin chat toi peer_id. Dang offline thi xep hang, khi ho ket noi se tu gui.
        Tra ve (trang_thai, message_id): "sent" / "queued" / "blocked" / "failed"."""
        if self.tofu.is_blocked(peer_id):
            return "blocked", None

        message = message.replace("\x00", "")
        if self._too_big(message):
            return "failed", None

        addr = self._find_active_addr(peer_id)
        if addr is not None:
            message_id = self.send_message_id(message, addr)
            if message_id is not None:
                return "sent", message_id

        # Khong gui duoc ngay -> luu lich su (trang thai queued) va xep hang
        row = self.history.add_message(peer_id, None, "out", self.username, message,
                                       time.time(), "", "queued")
        return self._queue_content(peer_id, message, row), None

    def _queue_content(self, peer_id, content, msg_row):
        """Cho noi dung vao hang doi cua peer_id va thu ket noi toi ho. Tra ve trang thai."""
        if self.history.add_outbox(peer_id, content, time.time(), msg_row) is None:
            if msg_row:
                self.history.update_row(msg_row, status="failed")
            return "failed"
        self._connect_in_background(peer_id)
        return "queued"

    def _deliver(self, peer_id, content):
        """Gui chuoi `content` bat ky (thuong la lenh nhom) toi peer_id, offline thi xep hang."""
        if self.tofu.is_blocked(peer_id):
            return "blocked"
        if self._too_big(content):
            return "failed"
        addr = self._find_active_addr(peer_id)
        if addr is not None and self._send_content(addr, content) is not None:
            return "sent"
        return self._queue_content(peer_id, content, None)

    def broadcast_message(self, message):
        """Gui message cho tat ca phien dang active. Tra ve (so_thanh_cong, so_that_bai)."""
        with self.peers_lock:
            addresses = []
            for addr, sess in self.peer_sessions.items():
                if sess["state"] == "active":
                    addresses.append(addr)

        sent = 0
        failed = 0
        for addr in addresses:
            if self.send_to_addr(message, addr):
                sent += 1
            else:
                failed += 1
        return sent, failed

    def send_raw_packet(self, packet, tcp_addr):
        """Gui nguyen mot goi tin da tao san (TransferManager dung de gui file)."""
        with self.peers_lock:
            sock = self.peers.get(tcp_addr)
            session = self.peer_sessions.get(tcp_addr)
        if sock is None:
            logger.warning("[NODE] send_raw_packet: no socket for %s", tcp_addr)
            return False

        lock = (session.get("send_lock") if session else None) or self._fallback_send_lock
        try:
            with lock:
                sock.sendall(self.protocol_handler.serialize(packet))
            if session is not None:
                session["last_file_time"] = time.time()    # de biet dang truyen file
            return True
        except OSError as exc:
            logger.error("[NODE] send_raw_packet failed: %s", exc)
            return False

    def send_typing(self, peer_id):
        """Bao cho peer_id biet minh dang go phim (goi toi da moi TYPING_MIN_GAP giay)."""
        addr = self._find_active_addr(peer_id)
        if addr is None:
            return False

        now = time.time()
        with self._misc_lock:
            if now - self.last_typing_sent.get(peer_id, 0) < TYPING_MIN_GAP:
                return False
            self.last_typing_sent[peer_id] = now
        return self._send_control(addr, {"op": "typing"}) is not None

    # ------------------------------------------------------------------
    # Heartbeat: ping do tre, doi khoa, day hang doi
    # ------------------------------------------------------------------

    def _send_heartbeats(self):
        """Cu moi PING_INTERVAL giay:
        - gui ping cho cac phien active (vua giu ket noi song, vua do do tre)
        - kiem tra co den luc doi khoa phien khong
        - thu gui lai cac tin dang cho trong hang doi"""
        while self.is_running:
            time.sleep(PING_INTERVAL)
            if not self.is_running:
                break

            with self.peers_lock:
                active = [a for a, s in self.peer_sessions.items() if s["state"] == "active"]

            for addr in active:
                self._send_control(addr, {"op": "ping", "t": time.time()})
                if REKEY_ENABLED:
                    self._maybe_rekey(addr)

            self._retry_queued()

    def _retry_queued(self):
        """Voi moi peer co tin cho: dang ket noi thi day hang doi, chua thi thu noi."""
        for peer_id in self.history.peers_with_outbox():
            if self._has_active_session(peer_id):
                self._start_flush(peer_id)
            else:
                self._connect_in_background(peer_id)

    def _start_flush(self, peer_id):
        self._run_in_thread(self._flush_outbox, "Flush", args=(peer_id,))

    def _flush_outbox(self, peer_id):
        """Gui lan luot cac tin dang cho cua peer_id."""
        with self._misc_lock:
            if peer_id in self.flushing:
                return
            self.flushing.add(peer_id)

        try:
            now = time.time()
            for row_id, content, ts, msg_row in self.history.get_outbox(peer_id):
                if now - ts > QUEUE_MAX_AGE:
                    self.history.delete_outbox(row_id)
                    if msg_row:
                        self.history.update_row(msg_row, status="expired")
                    continue

                addr = self._find_active_addr(peer_id)
                if addr is None:
                    return
                message_id = self._send_content(addr, content)
                if message_id is None:
                    return

                self.history.delete_outbox(row_id)
                if msg_row:
                    self.history.update_row(msg_row, status="sent", message_id=message_id)
        finally:
            with self._misc_lock:
                self.flushing.discard(peer_id)

    # ------------------------------------------------------------------
    # Cac ham cho GUI goi
    # ------------------------------------------------------------------

    def disconnect_peer(self, peer_id):
        """Nguoi dung chu dong ngat ket noi voi peer_id."""
        target = None
        target_addr = None
        with self.peers_lock:
            for addr, sess in self.peer_sessions.items():
                if sess.get("peer_id") == peer_id:
                    sess["closing"] = True      # de khong tu noi lai
                    target = self.peers.get(addr)
                    target_addr = addr
                    break

        if target is None:
            return False

        logger.info("[NODE] Disconnecting %s (user request)", peer_id[:12])
        self._send_control(target_addr, {"op": "bye"})
        self._remove_peer(target)
        return True

    def discover_peers(self):
        """Gui broadcast tim peer ngay lap tuc."""
        self.discovery.discover()

    def get_discovered_peers(self):
        """Tra ve ban sao danh sach peer da tim thay (peer_id -> thong tin)."""
        with self.discovery_lock:
            return dict(self.discovered_peers)

    def get_active_session_for_ip(self, ip):
        """Tim phien active cua may co dia chi ip (bat ke cong nao).
        Can thiet vi cong ma peer broadcast khac voi cong tam thoi cua ket noi that."""
        with self.peers_lock:
            for tcp_addr, sess in self.peer_sessions.items():
                if tcp_addr.startswith(ip + ":") and sess.get("state") == "active":
                    return tcp_addr
        return None

    def get_trust_state(self, peer_id):
        """Trang thai tin cay (TOFU) cua peer_id."""
        return self.tofu.get_trust_state(peer_id)

    def trust_peer(self, peer_id):
        """Danh dau peer_id la TRUSTED."""
        try:
            ok = self.tofu.trust_peer(peer_id)
        except Exception:
            logger.exception("[NODE] Failed to trust peer %s", peer_id[:12])
            return False
        self._refresh_trust(peer_id)
        return ok

    def block_peer(self, peer_id):
        """Chan peer_id va ngat ket noi hien tai cua ho."""
        try:
            ok = self.tofu.block_peer(peer_id)
        except Exception:
            logger.exception("[NODE] Failed to block peer %s", peer_id[:12])
            return False

        if ok:
            self._disconnect_peer_id(peer_id)
        self._refresh_trust(peer_id)
        return ok

    def unblock_peer(self, peer_id):
        """Bo chan peer_id."""
        try:
            ok = self.tofu.unblock_peer(peer_id)
        except Exception:
            logger.exception("[NODE] Failed to unblock peer %s", peer_id[:12])
            return False
        self._refresh_trust(peer_id)
        return ok

    def get_latency(self, peer_id):
        """Do tre khu hoi (ms) do duoc lan ping gan nhat, hoac None neu chua do."""
        with self.discovery_lock:
            info = self.discovered_peers.get(peer_id)
            if info is None:
                return None
            return info.get("latency_ms")

    def get_history(self, peer_id=None, group_id=None, limit=HISTORY_LIMIT):
        """Lich su chat: truyen peer_id (chat rieng) hoac group_id (chat nhom).
        Tra ve danh sach dict {id, peer_id, direction ("in"/"out"), sender, content,
        ts, status, group_id}, tin cu o dau."""
        return self.history.get_messages(peer_id, group_id, limit)

    # ------------------------------------------------------------------
    # Truyen file (chia manh, moi manh phai duoc ben nhan xac nhan)
    #
    #   Ben gui                               Ben nhan
    #   file_offer (ten, kich thuoc) ----->   kiem tra, mo file .part
    #                                <-----   file_accept (hoac file_reject)
    #   file_chunk #0                ----->   ghi vao file
    #                                <-----   file_ack #0
    #   ... lap lai cho tung manh ...
    #   file_done (sha256)           ----->   so sanh sha256, doi ten .part thanh ten that
    #                                <-----   file_result (ok / loi)
    #
    # Tat ca di trong cac goi MESSAGE da ma hoa nen khong can them loai goi tin vao protocol.py.
    # ------------------------------------------------------------------

    def send_file(self, peer_id, filepath):
        """Gui file cho peer_id (phai dang ket noi). Tra ve transfer_id, hoac None neu
        khong gui duoc (kem on_error). Tien do bao qua on_transfer_progress,
        ket qua cuoi cung qua on_transfer_complete."""
        if self.tofu.is_blocked(peer_id):
            self._report_error("Người này đang bị chặn")
            return None

        addr = self._find_active_addr(peer_id)
        if addr is None:
            self._report_error("Chưa kết nối với người này nên chưa gửi file được")
            return None

        try:
            size = os.path.getsize(filepath)
            is_file = os.path.isfile(filepath)
        except (OSError, TypeError, ValueError):
            self._report_error("Không đọc được file đã chọn")
            return None
        if not is_file or size <= 0:
            self._report_error("File rỗng hoặc không hợp lệ")
            return None
        if size > MAX_FILE_SIZE:
            self._report_error("File quá lớn (tối đa %d MB)" % (MAX_FILE_SIZE // (1024 * 1024)))
            return None

        transfer_id = os.urandom(6).hex()
        name = os.path.basename(filepath)
        t = {
            "id": transfer_id, "dir": "out", "peer_id": peer_id, "name": name,
            "size": size, "done": 0, "path": filepath, "state": "offering",
            "last_pct": -1, "reason": "", "ok": False, "acked_seq": -1,
            "cancel": threading.Event(),    # da bi huy / da ket thuc
            "accepted": threading.Event(),  # ben nhan da tra loi offer
            "ack": threading.Event(),       # ben nhan da xac nhan manh vua gui
            "result": threading.Event(),    # ben nhan da bao ket qua cuoi
        }
        with self.transfers_lock:
            too_many = len(self.transfers) >= MAX_TRANSFERS
            if not too_many:
                self.transfers[transfer_id] = t
        if too_many:
            self._report_error("Đang truyền quá nhiều file cùng lúc, thử lại sau")
            return None

        offer = {"op": "file_offer", "tid": transfer_id, "name": name, "size": size}
        if self._send_control(addr, offer) is None:
            with self.transfers_lock:
                self.transfers.pop(transfer_id, None)
            self._report_error("Gửi lời đề nghị chuyển file thất bại")
            return None

        self._touch_file(addr)
        self._fire_callback(self.on_transfer_started, transfer_id, peer_id, name, size, "out")
        self._run_in_thread(self._file_send_worker, "FileSend-" + transfer_id,
                            args=(transfer_id,))
        return transfer_id

    def cancel_transfer(self, transfer_id):
        """Huy 1 lan truyen file (ca gui lan nhan). Tra ve False neu khong co lan nao nhu vay."""
        if self._get_transfer(transfer_id) is None:
            return False
        self._finish_transfer(transfer_id, False, "", notify_peer=True)
        return True

    def get_transfer_info(self, transfer_id):
        """Thong tin lan truyen dang chay: {id, direction, peer_id, name, size, done, state},
        hoac None neu da ket thuc / khong co."""
        t = self._get_transfer(transfer_id)
        if t is None:
            return None
        return {"id": t["id"], "direction": t["dir"], "peer_id": t["peer_id"],
                "name": t["name"], "size": t["size"], "done": t["done"], "state": t["state"]}

    def _get_transfer(self, transfer_id):
        if not isinstance(transfer_id, str):
            return None
        with self.transfers_lock:
            return self.transfers.get(transfer_id)

    def _touch_file(self, tcp_addr):
        """Ghi nhan vua co goi file tren phien nay (de noi long gioi han toc do, hoan doi khoa)."""
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is not None:
                session["last_file_time"] = time.time()

    def _report_progress(self, t):
        pct = t["done"] * 100 // t["size"] if t["size"] > 0 else 100
        if pct != t["last_pct"]:
            t["last_pct"] = pct
            self._fire_callback(self.on_transfer_progress, t["id"], pct)

    def _file_send_worker(self, transfer_id):
        """Thread gui file: doi ben kia dong y, gui tung manh (cho xac nhan tung manh), bao xong."""
        t = self._get_transfer(transfer_id)
        if t is None:
            return
        peer_id = t["peer_id"]

        # 1) Doi ben kia dong y
        t["accepted"].wait(FILE_OFFER_TIMEOUT)
        if t["cancel"].is_set():
            return
        if t["state"] != "sending":
            self._finish_transfer(transfer_id, False,
                                  t["reason"] or "Người nhận không phản hồi hoặc từ chối file")
            return

        # 2) Gui tung manh, moi manh doi xac nhan roi moi gui manh ke tiep
        digest = hashlib.sha256()
        seq = 0
        try:
            with open(t["path"], "rb") as fh:
                while True:
                    if t["cancel"].is_set():
                        return
                    chunk = fh.read(FILE_CHUNK_SIZE)
                    if not chunk:
                        break
                    digest.update(chunk)

                    addr = self._find_active_addr(peer_id)
                    if addr is None:
                        self._finish_transfer(transfer_id, False, "Mất kết nối khi đang gửi file")
                        return

                    t["ack"].clear()
                    body = {"op": "file_chunk", "tid": transfer_id, "seq": seq,
                            "data": base64.b64encode(chunk).decode("ascii")}
                    if self._send_control(addr, body) is None:
                        self._finish_transfer(transfer_id, False, "Gửi file thất bại (lỗi mạng)")
                        return
                    self._touch_file(addr)

                    got_ack = t["ack"].wait(FILE_ACK_TIMEOUT)
                    if t["cancel"].is_set():
                        return
                    if not got_ack or t["acked_seq"] != seq:
                        self._finish_transfer(transfer_id, False,
                                              "Người nhận không xác nhận, đã hủy gửi file",
                                              notify_peer=True)
                        return

                    seq += 1
                    t["done"] += len(chunk)
                    self._report_progress(t)
        except OSError as exc:
            self._finish_transfer(transfer_id, False, f"Không đọc được file: {exc}",
                                  notify_peer=True)
            return

        # 3) Bao da gui het, doi ben nhan kiem tra sha256 va tra ket qua
        addr = self._find_active_addr(peer_id)
        if addr is None:
            self._finish_transfer(transfer_id, False, "Mất kết nối khi đang gửi file")
            return
        t["state"] = "finishing"
        done_msg = {"op": "file_done", "tid": transfer_id,
                    "sha256": digest.hexdigest(), "chunks": seq}
        if self._send_control(addr, done_msg) is None:
            self._finish_transfer(transfer_id, False, "Gửi file thất bại (lỗi mạng)")
            return

        got_result = t["result"].wait(FILE_ACK_TIMEOUT)
        if t["cancel"].is_set():
            return
        if got_result and t["ok"]:
            self._finish_transfer(transfer_id, True)
        else:
            self._finish_transfer(transfer_id, False,
                                  t["reason"] or "Người nhận không xác nhận file")

    def _finish_transfer(self, transfer_id, success, reason="", notify_peer=False):
        """Ket thuc 1 lan truyen (thanh cong / that bai / bi huy): don dep file tam, danh thuc
        thread gui file, goi on_transfer_complete. Goi lai lan 2 cho cung transfer_id thi bo qua."""
        with self.transfers_lock:
            t = self.transfers.pop(transfer_id, None)
        if t is None:
            return

        # Danh thuc thread gui file (neu dang cho) de no thoat
        t["cancel"].set()
        t["accepted"].set()
        t["ack"].set()
        t["result"].set()

        fh = t.get("fh")
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass

        path = t["path"]
        if t["dir"] == "in" and not success:
            path = None     # nhan that bai thi khong co file
            tmp = t.get("tmp")
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

        if notify_peer:
            addr = self._find_active_addr(t["peer_id"])
            if addr is not None:
                self._send_control(addr, {"op": "file_cancel", "tid": transfer_id})

        self._fire_callback(self.on_transfer_complete, transfer_id, path, success)
        if not success and reason:
            self._report_error(reason)

    def _abort_transfers_of(self, peer_id):
        """Mat ket noi voi peer_id: huy moi lan truyen file voi ho."""
        with self.transfers_lock:
            ids = [tid for tid, t in self.transfers.items() if t["peer_id"] == peer_id]
        for transfer_id in ids:
            self._finish_transfer(transfer_id, False, "Mất kết nối trong lúc truyền file")

    @staticmethod
    def _safe_filename(name):
        """Lam sach ten file nhan tu mang: bo thu muc (chong ../), doi ky tu la thanh '_'."""
        name = os.path.basename(str(name).replace("\\", "/"))
        cleaned = ""
        for ch in name:
            if ch.isalnum() or ch in " ._-()[]":
                cleaned += ch
            else:
                cleaned += "_"
        cleaned = cleaned.strip(" .")
        if cleaned == "":
            cleaned = "file"
        return cleaned[:100]

    @staticmethod
    def _unique_path(folder, name):
        """Duong dan trong folder chua co file nao trung ten (them (1), (2), ... neu can)."""
        base, ext = os.path.splitext(name)
        path = os.path.join(folder, name)
        counter = 1
        while os.path.exists(path) or os.path.exists(path + ".part"):
            path = os.path.join(folder, f"{base} ({counter}){ext}")
            counter += 1
        return path

    # --- cac lenh dieu khien cua truyen file ---

    def _ctl_file_offer(self, data, tcp_addr, peer_id):
        """Co nguoi muon gui file: kiem tra roi dong y (mo file .part de ghi) hoac tu choi."""
        transfer_id = data.get("tid")
        name = data.get("name")
        size = data.get("size")
        if not isinstance(transfer_id, str) or not 0 < len(transfer_id) <= 32:
            return
        if not isinstance(name, str) or not isinstance(size, int) or isinstance(size, bool):
            return

        def reject(reason):
            self._send_control(tcp_addr, {"op": "file_reject", "tid": transfer_id,
                                          "reason": reason})

        if peer_id == "":
            reject("Chưa xác thực")
            return
        # Danh tinh khong khop voi lan truoc (co the bi gia mao) thi khong nhan file
        if "MISMATCH" in str(self.tofu.get_trust_state(peer_id)).upper():
            reject("Danh tính của bạn không khớp với lần trước, người nhận từ chối file")
            return
        if size <= 0 or size > MAX_FILE_SIZE:
            reject("File quá lớn hoặc không hợp lệ")
            return

        safe_name = self._safe_filename(name)
        try:
            os.makedirs(self.download_dir, exist_ok=True)
            final_path = self._unique_path(self.download_dir, safe_name)
            tmp_path = final_path + ".part"
            fh = open(tmp_path, "wb")
        except OSError as exc:
            reject("Người nhận không ghi được file")
            self._report_error(f"Không ghi được file nhận về: {exc}")
            return

        t = {
            "id": transfer_id, "dir": "in", "peer_id": peer_id, "name": safe_name,
            "size": size, "done": 0, "path": final_path, "tmp": tmp_path, "fh": fh,
            "hash": hashlib.sha256(), "expected_seq": 0, "state": "receiving",
            "last_pct": -1, "reason": "", "ok": False, "acked_seq": -1,
            "cancel": threading.Event(), "accepted": threading.Event(),
            "ack": threading.Event(), "result": threading.Event(),
        }
        with self.transfers_lock:
            refuse = transfer_id in self.transfers or len(self.transfers) >= MAX_TRANSFERS
            if not refuse:
                self.transfers[transfer_id] = t
        if refuse:
            fh.close()
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            reject("Người nhận đang bận nhiều file khác")
            return

        self._touch_file(tcp_addr)
        self._send_control(tcp_addr, {"op": "file_accept", "tid": transfer_id})
        self._fire_callback(self.on_transfer_started, transfer_id, peer_id, safe_name, size, "in")

    def _ctl_file_accept(self, data, tcp_addr, peer_id):
        t = self._get_transfer(data.get("tid"))
        if t is None or t["dir"] != "out" or t["peer_id"] != peer_id:
            return
        t["state"] = "sending"
        t["accepted"].set()

    def _ctl_file_reject(self, data, tcp_addr, peer_id):
        t = self._get_transfer(data.get("tid"))
        if t is None or t["dir"] != "out" or t["peer_id"] != peer_id:
            return
        t["reason"] = str(data.get("reason", ""))[:100]
        t["accepted"].set()     # state van la "offering" -> worker se ket thuc that bai

    def _ctl_file_chunk(self, data, tcp_addr, peer_id):
        """Nhan 1 manh: dung thu tu thi ghi vao file va xac nhan, sai thi huy ca lan truyen."""
        t = self._get_transfer(data.get("tid"))
        if t is None or t["dir"] != "in" or t["peer_id"] != peer_id:
            return
        transfer_id = t["id"]

        seq = data.get("seq")
        raw = data.get("data")
        if isinstance(seq, bool) or seq != t["expected_seq"] or not isinstance(raw, str):
            self._finish_transfer(transfer_id, False,
                                  "Nhận file bị lỗi (mất hoặc sai thứ tự gói), đã hủy",
                                  notify_peer=True)
            return
        try:
            chunk = base64.b64decode(raw, validate=True)
        except ValueError:
            self._finish_transfer(transfer_id, False, "Nhận file bị lỗi (dữ liệu hỏng), đã hủy",
                                  notify_peer=True)
            return
        if t["done"] + len(chunk) > t["size"]:
            self._finish_transfer(transfer_id, False, "File nhận về lớn hơn khai báo, đã hủy",
                                  notify_peer=True)
            return

        try:
            t["fh"].write(chunk)
        except (OSError, ValueError):
            if self._get_transfer(transfer_id) is not None:    # chua bi huy tu noi khac
                self._finish_transfer(transfer_id, False, "Không ghi được file nhận về",
                                      notify_peer=True)
            return

        t["hash"].update(chunk)
        t["done"] += len(chunk)
        t["expected_seq"] += 1
        self._touch_file(tcp_addr)
        self._send_control(tcp_addr, {"op": "file_ack", "tid": transfer_id, "seq": seq})
        self._report_progress(t)

    def _ctl_file_ack(self, data, tcp_addr, peer_id):
        t = self._get_transfer(data.get("tid"))
        seq = data.get("seq")
        if t is None or t["dir"] != "out" or t["peer_id"] != peer_id:
            return
        if not isinstance(seq, int) or isinstance(seq, bool):
            return
        t["acked_seq"] = seq
        t["ack"].set()

    def _ctl_file_done(self, data, tcp_addr, peer_id):
        """Ben gui bao da gui het: kiem tra kich thuoc + sha256, doi ten .part, tra ket qua."""
        t = self._get_transfer(data.get("tid"))
        if t is None or t["dir"] != "in" or t["peer_id"] != peer_id:
            return
        transfer_id = t["id"]

        ok = t["done"] == t["size"] and data.get("sha256") == t["hash"].hexdigest()
        if ok:
            try:
                t["fh"].close()
                os.replace(t["tmp"], t["path"])
            except (OSError, ValueError):
                ok = False

        reason = "" if ok else "File nhận về bị lỗi (sai kích thước hoặc sai mã sha256)"
        self._send_control(tcp_addr, {"op": "file_result", "tid": transfer_id,
                                      "ok": ok, "reason": reason})
        self._finish_transfer(transfer_id, ok, reason)

    def _ctl_file_result(self, data, tcp_addr, peer_id):
        t = self._get_transfer(data.get("tid"))
        if t is None or t["dir"] != "out" or t["peer_id"] != peer_id:
            return
        t["ok"] = data.get("ok") is True
        t["reason"] = str(data.get("reason", ""))[:100]
        t["result"].set()

    def _ctl_file_cancel(self, data, tcp_addr, peer_id):
        t = self._get_transfer(data.get("tid"))
        if t is None or t["peer_id"] != peer_id:
            return
        self._finish_transfer(t["id"], False, "Đối phương đã hủy việc truyền file")

    # ------------------------------------------------------------------
    # Chat nhom
    # ------------------------------------------------------------------

    def create_group(self, name, member_ids):
        """Tao nhom gom minh va member_ids, gui loi moi cho tung thanh vien
        (thanh vien offline thi xep hang). Tra ve group_id, hoac None neu qua dong."""
        members = {self.my_id: self.username}
        for peer_id in member_ids:
            if peer_id != self.my_id:
                members[peer_id] = self._username_of(peer_id)
        if len(members) > GROUP_MAX_MEMBERS:
            return None

        group_id = os.urandom(4).hex()
        name = name.strip()[:50]
        if name == "":
            name = "Nhom moi"

        with self.groups_lock:
            self.groups[group_id] = {"name": name, "members": dict(members)}
        self.history.save_group(group_id, name, members)

        invite = CTL_PREFIX + json.dumps(
            {"op": "group_invite", "gid": group_id, "name": name, "members": members})
        for peer_id in members:
            if peer_id != self.my_id:
                self._deliver(peer_id, invite)

        self._fire_callback(self.on_group_update, group_id)
        return group_id

    def send_group_message(self, group_id, text):
        """Gui text cho tung thanh vien trong nhom. Tra ve (so_da_gui, so_xep_hang)."""
        with self.groups_lock:
            group = self.groups.get(group_id)
            members = list(group["members"]) if group else []
        if group is None:
            return 0, 0

        text = text.replace("\x00", "")
        body = CTL_PREFIX + json.dumps(
            {"op": "group_msg", "gid": group_id, "text": text, "ts": time.time()})

        sent = 0
        queued = 0
        for peer_id in members:
            if peer_id == self.my_id:
                continue
            status = self._deliver(peer_id, body)
            if status == "sent":
                sent += 1
            elif status == "queued":
                queued += 1

        self.history.add_message(self.my_id, group_id, "out", self.username, text,
                                 time.time(), "", "sent")
        return sent, queued

    def get_groups(self):
        """Ban sao danh sach nhom: {group_id: {"name": ..., "members": {peer_id: ten}}}."""
        with self.groups_lock:
            result = {}
            for group_id, group in self.groups.items():
                result[group_id] = {"name": group["name"], "members": dict(group["members"])}
            return result

    def _username_of(self, peer_id):
        """Tim ten hien thi cua peer_id (trong danh sach da tim thay hoac phien dang co)."""
        with self.discovery_lock:
            info = self.discovered_peers.get(peer_id)
            if info is not None:
                return info.get("username", "Unknown")
        with self.peers_lock:
            for sess in self.peer_sessions.values():
                if sess.get("peer_id") == peer_id and sess.get("username"):
                    return sess["username"]
        return "Unknown"

    # ------------------------------------------------------------------
    # Trao doi danh sach peer (PEX)
    # ------------------------------------------------------------------

    def request_peers(self, peer_id):
        """Hoi peer_id (dang ket noi) xem ho biet nhung peer nao."""
        addr = self._find_active_addr(peer_id)
        if addr is None:
            return False
        return self._request_peers_from(addr)

    def _request_peers_from(self, tcp_addr):
        with self._misc_lock:
            self.pex_waiting[tcp_addr] = time.time()
        return self._send_control(tcp_addr, {"op": "pex_request"}) is not None

    def get_suggested_peers(self):
        """Danh sach peer duoc goi y qua PEX ma minh chua biet.
        Moi phan tu: {peer_id, username, ip, port, from_peer}. De ket noi thi goi
        connect_to_peer(ip, port) - handshake se xac thuc danh tinh that su."""
        with self.discovery_lock:
            known = set(self.discovered_peers)
        with self._misc_lock:
            return [dict(p) for p in self.suggested_peers.values()
                    if p["peer_id"] not in known and not self._has_active_session(p["peer_id"])]

    # ------------------------------------------------------------------
    # Nhan ket noi den
    # ------------------------------------------------------------------

    def _accept_connections(self):
        """Thread chap nhan ket noi TCP tu may khac."""
        if self.server_socket is None:
            return

        while self.is_running:
            try:
                client_socket, address = self.server_socket.accept()
            except socket.timeout:
                continue
            except OSError:
                if self.is_running:
                    logger.error("[NODE] Accept error")
                break

            ip = address[0]
            tcp_addr = f"{ip}:{address[1]}"
            logger.info("[NODE] Incoming connection from %s", tcp_addr)

            # IP cua peer da bi chan thi tu choi luon, khong can bat tay
            if self._is_ip_blocked(ip):
                logger.info("[NODE] Rejected blocked IP %s", ip)
                client_socket.close()
                continue

            client_socket.settimeout(RECV_TIMEOUT)

            if not self._register_peer(tcp_addr, client_socket, False):
                client_socket.close()
                continue

            self._start_receive_thread(tcp_addr, client_socket)
            self._schedule_handshake_timeout(tcp_addr)

    # ------------------------------------------------------------------
    # Nhan goi tin
    # ------------------------------------------------------------------

    def _receive_messages(self, peer_socket):
        """Doc goi tin tu 1 ket noi va chuyen cho ham xu ly tuong ung.
        Moi ket noi chay trong 1 thread rieng."""
        while self.is_running:
            try:
                packet = self.protocol_handler.receive_packet(peer_socket)

                # None nghia la ben kia dong ket noi (hoac loi doc)
                if packet is None:
                    self._remove_peer(peer_socket)
                    break

                self._dispatch_packet(packet, peer_socket)

            except socket.timeout:
                addr = self._get_tcp_addr(peer_socket)
                logger.warning("[NODE] Receive timeout, dropping %s", addr)
                self._remove_peer(peer_socket)
                break
            except ConnectionError:
                # Ben kia ngat dot ngot (reset / broken pipe) - khong can ghi loi
                self._remove_peer(peer_socket)
                break
            except Exception as exc:
                # Socket da bi go khoi peers nghia la chinh minh vua dong no (ngat chu dong)
                # -> loi doc luc nay la binh thuong, khong can ghi
                if self.is_running and self._get_tcp_addr(peer_socket) is not None:
                    logger.error("[NODE] Receive error: %s", exc)
                self._remove_peer(peer_socket)
                break

    def _dispatch_packet(self, packet, peer_socket):
        """Xem loai goi tin roi goi ham xu ly phu hop."""
        msg_type = packet.get("type", "")

        if msg_type == PacketType.HANDSHAKE:
            self._handle_handshake(packet, peer_socket)
        elif msg_type == PacketType.HANDSHAKE_ACK:
            self._handle_handshake_ack(packet, peer_socket)
        elif msg_type == PacketType.SESSION_KEY:
            self._handle_session_key(packet, peer_socket)
        elif msg_type == PacketType.MESSAGE:
            self._handle_message(packet, peer_socket)
        elif msg_type in PacketType.FILE_TYPES:
            self._handle_file_packet(packet, peer_socket)
        elif msg_type == PacketType.PING:
            pass    # Ban cu gui PING tran; chi can nhan duoc la du (timeout duoc tinh lai)
        else:
            logger.debug("[NODE] Unknown packet type '%s'", msg_type)

    # ------------------------------------------------------------------
    # Handshake co xac thuc (challenge-response)
    # ------------------------------------------------------------------

    def _send_handshake(self, peer_socket):
        """Ben chu dong gui HANDSHAKE dau tien."""
        packet = {
            "type": PacketType.HANDSHAKE,
            "username": self.username,
            "version": PROTOCOL_VERSION,
            "listen_port": self.port,
            "public_key": RSAUtils.serialize_public_key(self.public_key),
        }
        try:
            peer_socket.sendall(self.protocol_handler.serialize(packet))
            return True
        except OSError as exc:
            logger.error("[NODE] Handshake send failed: %s", exc)
            return False

    def _handle_handshake(self, packet, peer_socket):
        """Ben bi dong nhan HANDSHAKE: kiem tra roi tra HANDSHAKE_ACK kem challenge."""
        if not self.protocol_handler.validate_packet(packet):
            self._remove_peer(peer_socket)
            return

        tcp_addr = self._get_tcp_addr(peer_socket)
        if tcp_addr is None:
            return

        # Hai ban khac phien ban giao thuc thi khong noi chuyen duoc
        if packet.get("version") != PROTOCOL_VERSION:
            logger.warning("[NODE] Protocol version mismatch from %s: got %r, need %r",
                           tcp_addr, packet.get("version"), PROTOCOL_VERSION)
            self._report_error(f"Phiên bản giao thức của {tcp_addr} không khớp, không kết nối được")
            self._remove_peer(peer_socket)
            return

        # Public key phai doc duoc
        pub_key = packet.get("public_key", "")
        try:
            initiator_key = RSAUtils.load_public_key(pub_key)
        except Exception:
            logger.warning("[NODE] Invalid public key in handshake from %s", tcp_addr)
            self._remove_peer(peer_socket)
            return

        # peer_id tinh tu public key; neu bi chan thi dong luon
        peer_id = generate_peer_id(pub_key)
        if self.tofu.is_blocked(peer_id):
            logger.info("[NODE] Handshake rejected, %s is BLOCKED", peer_id[:12])
            self._remove_peer(peer_socket)
            return

        # Thu thach: nonce ngau nhien chi nguoi giu private key cua initiator giai duoc
        nonce = os.urandom(16)
        try:
            challenge = RSAUtils.encrypt(initiator_key, nonce).hex()
        except Exception as exc:
            logger.warning("[NODE] Cannot build challenge for %s: %s", tcp_addr, exc)
            self._remove_peer(peer_socket)
            return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is None or session["state"] != "pending":
                return
            session["peer_id"] = peer_id
            session["public_key"] = pub_key
            session["username"] = packet.get("username", "Unknown")
            session["listen_port"] = packet.get("listen_port")
            session["expected_proof"] = nonce.hex()

        ack = {
            "type": PacketType.HANDSHAKE_ACK,
            "status": "ok",
            "public_key": RSAUtils.serialize_public_key(self.public_key),
            "challenge": challenge,
            "username": self.username,
        }
        try:
            peer_socket.sendall(self.protocol_handler.serialize(ack))
        except OSError as exc:
            logger.error("[NODE] ACK send failed: %s", exc)
            self._remove_peer(peer_socket)

    def _handle_handshake_ack(self, packet, peer_socket):
        """Ben chu dong nhan HANDSHAKE_ACK: giai challenge, luu public key, gui khoa phien."""
        if not self.protocol_handler.validate_packet(packet):
            self._remove_peer(peer_socket)
            return

        tcp_addr = self._get_tcp_addr(peer_socket)
        if tcp_addr is None:
            return

        if packet.get("status") != "ok":
            logger.warning("[NODE] ACK status not ok from %s", tcp_addr)
            self._remove_peer(peer_socket)
            return

        pub_key = packet.get("public_key", "")
        try:
            RSAUtils.load_public_key(pub_key)
        except Exception:
            logger.warning("[NODE] Invalid public key in ACK from %s", tcp_addr)
            self._remove_peer(peer_socket)
            return

        peer_id = generate_peer_id(pub_key)
        if self.tofu.is_blocked(peer_id):
            logger.info("[NODE] ACK rejected, %s is BLOCKED", peer_id[:12])
            self._remove_peer(peer_socket)
            return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is None or session["state"] != "pending":
                return
            is_initiator = session["is_initiator"]

        proof = None
        if is_initiator:
            # Giai challenge bang private key de chung minh minh la chu cua public key da gui
            try:
                nonce = RSAUtils.decrypt(self.private_key, bytes.fromhex(packet.get("challenge", "")))
                proof = nonce.hex()
            except Exception:
                logger.warning("[NODE] Missing or bad challenge from %s "
                               "(peer running an old version?)", tcp_addr)
                self._report_error(f"{tcp_addr} không xác thực được (có thể đang dùng bản cũ)")
                self._remove_peer(peer_socket)
                return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is None:
                return
            session["peer_id"] = peer_id
            session["public_key"] = pub_key
            session["proof_to_send"] = proof
            session["username"] = str(packet.get("username", "Unknown"))[:32]

        # Chi ben chu dong moi tao va gui khoa phien
        if is_initiator:
            self._send_session_key(peer_socket, tcp_addr)

    def _send_session_key(self, peer_socket, tcp_addr):
        """Tao khoa phien ngau nhien, ma hoa bang public key cua peer roi gui di,
        kem proof (tra loi challenge cua peer) va challenge moi cho peer."""
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            peer_key_text = session.get("public_key") if session else None
            proof = session.get("proof_to_send") if session else None

        if not peer_key_text or not proof:
            logger.warning("[NODE] No public key or proof for %s", tcp_addr)
            self._remove_peer(peer_socket)
            return

        try:
            peer_public_key = RSAUtils.load_public_key(peer_key_text)
        except Exception as exc:
            logger.error("[NODE] Cannot load peer public key: %s", exc)
            self._remove_peer(peer_socket)
            return

        # Khoa Fernet = 32 byte ngau nhien ma hoa base64 (url-safe)
        session_key = base64.urlsafe_b64encode(os.urandom(32))
        encrypted_key = RSAUtils.encrypt(peer_public_key, session_key)

        # Thu thach de kiem tra B co private key that khong
        nonce = os.urandom(16)
        challenge = RSAUtils.encrypt(peer_public_key, nonce)

        packet = {
            "type": PacketType.SESSION_KEY,
            "payload": encrypted_key.hex(),
            "proof": proof,
            "challenge": challenge.hex(),
        }
        try:
            peer_socket.sendall(self.protocol_handler.serialize(packet))
        except OSError as exc:
            logger.error("[NODE] Session key send failed: %s", exc)
            self._remove_peer(peer_socket)
            return

        # Chua active: cho B gui auth_proof (tra loi challenge) roi moi active
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is not None:
                session["session_key"] = session_key
                session["crypto"] = CryptoHandler(key=session_key)
                session["expected_proof"] = nonce.hex()
                session["state"] = "verifying"
                session["key_time"] = time.time()

    def _handle_session_key(self, packet, peer_socket):
        """Ben bi dong nhan SESSION_KEY: kiem tra proof, giai ma khoa phien, phien active."""
        tcp_addr = self._get_tcp_addr(peer_socket)
        if tcp_addr is None:
            return

        if not self.protocol_handler.validate_packet(packet):
            self._remove_peer(peer_socket)
            return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is None or session["state"] != "pending":
                return
            expected = session.get("expected_proof")

        # Ben kia phai giai duoc challenge ta gui trong ACK
        if expected is None or packet.get("proof") != expected:
            logger.warning("[NODE] Auth failed from %s: wrong proof (not the key owner?)", tcp_addr)
            self._report_error(f"Xác thực thất bại với {tcp_addr}: có thể có người đang giả mạo")
            self._remove_peer(peer_socket)
            return

        try:
            session_key = RSAUtils.decrypt(self.private_key, bytes.fromhex(packet.get("payload", "")))
            their_nonce = RSAUtils.decrypt(self.private_key, bytes.fromhex(packet.get("challenge", "")))
            crypto = CryptoHandler(key=session_key)
        except Exception as exc:
            logger.warning("[NODE] Session key decrypt failed from %s: %s", tcp_addr, exc)
            self._remove_peer(peer_socket)
            return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is None:
                return
            session["session_key"] = session_key
            session["crypto"] = crypto
            session["expected_proof"] = None

        if not self._activate_session(tcp_addr):
            return

        # Tra loi thu thach cua ben kia de ho biet minh cung co private key that
        self._send_control(tcp_addr, {"op": "auth_proof", "proof": their_nonce.hex()})

    def _activate_session(self, tcp_addr):
        """Ca 2 ben goi khi da xac thuc xong: chuyen sang active, dong phien trung,
        bao GUI, day hang doi tin offline, hoi danh sach peer."""
        old_sock = None
        old_addr = None
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is None:
                return False
            peer_id = session.get("peer_id") or ""

            # Hai ben bam Connect cung luc co the tao ra 2 phien cho cung 1 peer.
            # Tim phien cu de dong (dong sau khi nha khoa).
            if peer_id != "":
                for addr, other in self.peer_sessions.items():
                    if (addr != tcp_addr
                            and other.get("peer_id") == peer_id
                            and other.get("state") == "active"):
                        old_sock = self.peers.get(addr)
                        old_addr = addr
                        other["closing"] = True
                        break

            session["state"] = "active"
            session["was_active"] = True
            session["key_time"] = time.time()

        if old_sock is not None:
            logger.info("[NODE] Duplicate session for %s, closing older %s", peer_id[:12], old_addr)
            self._remove_peer(old_sock)

        self._sync_discovery_on_connect(peer_id, tcp_addr)
        logger.info("[NODE] Session active with %s (peer %s)", tcp_addr, peer_id[:12])
        self._fire_callback(self.on_connected, peer_id, tcp_addr)

        if peer_id != "":
            self._start_flush(peer_id)
        self._request_peers_from(tcp_addr)
        return True

    def _schedule_handshake_timeout(self, tcp_addr):
        """Sau HANDSHAKE_TIMEOUT giay, neu phien chua active thi ngat ket noi."""
        def kiem_tra():
            with self.peers_lock:
                session = self.peer_sessions.get(tcp_addr)
                if session is None or session["state"] == "active":
                    return
                sock = self.peers.get(tcp_addr)
            if sock is not None:
                logger.warning("[NODE] Handshake/auth timeout, dropping %s", tcp_addr)
                self._report_error(f"Bắt tay với {tcp_addr} quá thời gian, đã ngắt")
                self._remove_peer(sock)

        timer = threading.Timer(HANDSHAKE_TIMEOUT, kiem_tra)
        timer.daemon = True
        timer.start()

    # ------------------------------------------------------------------
    # Xu ly tin nhan chat va lenh dieu khien
    # ------------------------------------------------------------------

    def _check_rate_limit(self, tcp_addr):
        """False neu tcp_addr gui qua RATE_MAX tin trong RATE_WINDOW giay gan nhat."""
        now = time.time()

        # Dang truyen file thi cho phep nhieu goi hon (moi manh file la 1 goi)
        limit = RATE_MAX
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is not None and now - session.get("last_file_time", 0) < FILE_RATE_WINDOW:
                limit = RATE_MAX_FILE

        with self._msg_rate_lock:
            times = self.msg_times.get(tcp_addr, [])

            # Chi giu lai cac lan gui nam trong cua so thoi gian
            times = [t for t in times if now - t <= RATE_WINDOW]

            if len(times) >= limit:
                self.msg_times[tcp_addr] = times
                return False

            times.append(now)
            self.msg_times[tcp_addr] = times
            return True

    def _is_message_stale(self, packet):
        """True neu timestamp bi thieu, sai dinh dang, khong co mui gio,
        hoac tin nhan cu hon MAX_MESSAGE_AGE giay."""
        short_id = str(packet.get("message_id", ""))[:8]

        try:
            sent_time = datetime.fromisoformat(packet["timestamp"])
            if sent_time.tzinfo is None:
                # Khong co mui gio thi khong tru duoc cho gio hien tai
                raise ValueError("timestamp has no timezone")
            age = (datetime.now(timezone.utc) - sent_time).total_seconds()
        except (KeyError, ValueError, TypeError):
            logger.warning("[NODE] Bad timestamp, dropping message %s", short_id)
            return True

        if age > MAX_MESSAGE_AGE:
            logger.debug("[NODE] Old message dropped (%.0fs): %s", age, short_id)
            return True
        return False

    def _is_duplicate_message(self, message_id):
        """True neu message_id da nhan truoc do. Neu chua thi ghi nho lai."""
        with self._seen_lock:
            if message_id in self.seen_ids:
                return True
            self.seen_ids.append(message_id)
            if len(self.seen_ids) > MAX_SEEN_IDS:
                self.seen_ids.pop(0)     # bo id cu nhat
            return False

    def _handle_message(self, packet, peer_socket):
        """Kiem tra, giai ma goi MESSAGE roi: la lenh dieu khien thi xu ly, la tin chat thi bao GUI."""
        tcp_addr = self._get_tcp_addr(peer_socket)
        if tcp_addr is None:
            return

        # Lay het thong tin phien trong 1 lan khoa de du lieu khong bi doi giua chung
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is None:
                return
            state = session["state"]
            sender_pid = session.get("peer_id")
            crypto = session.get("crypto")
            old_crypto = session.get("old_crypto")
            old_until = session.get("old_crypto_until", 0)

        # "verifying": ben chu dong dang cho auth_proof, chi nhan duy nhat lenh do
        if state != "active" and state != "verifying":
            return

        if not self._check_rate_limit(tcp_addr):
            logger.warning("[NODE] Rate limit exceeded for %s, message dropped", tcp_addr)
            return

        if not self.protocol_handler.validate_packet(packet):
            return

        if self._is_message_stale(packet):
            return

        message_id = packet["message_id"]
        if self._is_duplicate_message(message_id):
            logger.debug("[NODE] Duplicate message dropped: %s", message_id[:8])
            return

        if sender_pid and self.tofu.is_blocked(sender_pid):
            logger.debug("[NODE] Message dropped, %s is BLOCKED", sender_pid[:12])
            return

        try:
            content = self.protocol_handler.decrypt_payload(packet, crypto=crypto)
        except Exception as exc:
            content = None
            # Vua doi khoa: goi do ben kia gui truoc khi ho nhan duoc khoa moi van dung khoa cu
            if old_crypto is not None and time.time() < old_until:
                try:
                    content = self.protocol_handler.decrypt_payload(packet, crypto=old_crypto)
                except Exception:
                    content = None
            if content is None:
                logger.warning("[NODE] Decrypt failed from %s: %s", tcp_addr, exc)
                return

        if content.startswith(CTL_PREFIX):
            self._handle_control(content[len(CTL_PREFIX):], tcp_addr, sender_pid or "", state)
            return

        if state != "active":
            return

        sender_name = packet.get("sender", "Unknown")
        now_ts = time.time()
        self.history.add_message(sender_pid or "", None, "in", sender_name, content,
                                 now_ts, message_id, "received")
        self._fire_callback(self.on_message_received, sender_pid or "", content, now_ts)

        # Bao cho nguoi gui biet da nhan duoc
        self._send_control(tcp_addr, {"op": "ack", "id": message_id})

    def _handle_control(self, raw, tcp_addr, peer_id, state):
        """Xu ly 1 lenh dieu khien (chuoi JSON sau CTL_PREFIX)."""
        try:
            data = json.loads(raw)
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        op = data.get("op")

        # Chua xac thuc xong thi chi chap nhan auth_proof; xong roi thi khong nhan lai
        if state == "verifying" and op != "auth_proof":
            return
        if state == "active" and op == "auth_proof":
            return

        handlers = {
            "auth_proof": self._ctl_auth_proof,
            "ping": self._ctl_ping,
            "pong": self._ctl_pong,
            "ack": self._ctl_ack,
            "typing": self._ctl_typing,
            "bye": self._ctl_bye,
            "rekey": self._ctl_rekey,
            "pex_request": self._ctl_pex_request,
            "pex_response": self._ctl_pex_response,
            "group_invite": self._ctl_group_invite,
            "group_msg": self._ctl_group_msg,
            "file_offer": self._ctl_file_offer,
            "file_accept": self._ctl_file_accept,
            "file_reject": self._ctl_file_reject,
            "file_chunk": self._ctl_file_chunk,
            "file_ack": self._ctl_file_ack,
            "file_done": self._ctl_file_done,
            "file_result": self._ctl_file_result,
            "file_cancel": self._ctl_file_cancel,
        }
        handler = handlers.get(op)
        if handler is None:
            logger.debug("[NODE] Unknown control op %r", op)
            return
        handler(data, tcp_addr, peer_id)

    # --- cac lenh dieu khien ---

    def _ctl_auth_proof(self, data, tcp_addr, peer_id):
        """Ben chu dong: ben kia tra loi challenge -> xac thuc xong, phien active."""
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            expected = session.get("expected_proof") if session else None
        if expected is None or data.get("proof") != expected:
            logger.warning("[NODE] Auth failed from %s: bad auth_proof", tcp_addr)
            self._report_error(f"Xác thực thất bại với {tcp_addr}: có thể có người đang giả mạo")
            self._drop_addr(tcp_addr)
            return
        with self.peers_lock:
            session["expected_proof"] = None
        self._activate_session(tcp_addr)

    def _ctl_ping(self, data, tcp_addr, peer_id):
        self._send_control(tcp_addr, {"op": "pong", "t": data.get("t")})

    def _ctl_pong(self, data, tcp_addr, peer_id):
        """Tinh do tre = bay gio - luc gui ping, luu vao phien va danh sach peer."""
        try:
            rtt_ms = int((time.time() - float(data.get("t"))) * 1000)
        except (TypeError, ValueError):
            return
        if rtt_ms < 0 or rtt_ms > 60000:
            return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is not None:
                session["latency_ms"] = rtt_ms

        info_copy = None
        with self.discovery_lock:
            info = self.discovered_peers.get(peer_id)
            if info is not None:
                info["latency_ms"] = rtt_ms
                info_copy = dict(info)
        if info_copy is not None:
            self._notify_peer(info_copy)

    def _ctl_ack(self, data, tcp_addr, peer_id):
        message_id = data.get("id")
        if not isinstance(message_id, str) or peer_id == "":
            return
        self.history.set_status(message_id, "delivered", peer_id)
        self._fire_callback(self.on_message_status, peer_id, message_id, "delivered")

    def _ctl_typing(self, data, tcp_addr, peer_id):
        self._fire_callback(self.on_typing, peer_id)

    def _ctl_bye(self, data, tcp_addr, peer_id):
        """Ben kia chu dong ngat: danh dau de minh khong tu noi lai."""
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is not None:
                session["closing"] = True

    def _ctl_rekey(self, data, tcp_addr, peer_id):
        """Ben kia doi khoa phien: giai ma khoa moi bang private key roi chuyen sang dung."""
        try:
            new_key = RSAUtils.decrypt(self.private_key, bytes.fromhex(data.get("key", "")))
            new_crypto = CryptoHandler(key=new_key)
        except Exception as exc:
            # Neu khong ap dung duoc, hai ben se lech khoa -> ngat de ket noi lai cho sach
            logger.warning("[NODE] Rekey failed from %s: %s", tcp_addr, exc)
            self._drop_addr(tcp_addr)
            return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            if session is not None:
                session["old_crypto"] = session.get("crypto")
                session["old_crypto_until"] = time.time() + REKEY_GRACE
                session["crypto"] = new_crypto
                session["session_key"] = new_key
                session["key_time"] = time.time()
        logger.info("[NODE] Session key rotated with %s", tcp_addr)

    def _ctl_pex_request(self, data, tcp_addr, peer_id):
        """Gui cho ben kia danh sach peer minh biet (khong gom chinh ho va peer bi chan)."""
        shared = {}

        with self.discovery_lock:
            for pid, info in self.discovered_peers.items():
                if pid != peer_id and info.get("status") == "online":
                    shared[pid] = {"peer_id": pid, "username": info.get("username", "?"),
                                   "ip": info.get("ip"), "port": info.get("port")}

        # Ca peer minh dang ket noi nhung chua tim thay qua UDP
        with self.peers_lock:
            for addr, sess in self.peer_sessions.items():
                pid = sess.get("peer_id")
                if (sess.get("state") == "active" and pid and pid != peer_id
                        and pid not in shared and sess.get("listen_port")):
                    shared[pid] = {"peer_id": pid, "username": sess.get("username", "?"),
                                   "ip": addr.rsplit(":", 1)[0], "port": sess.get("listen_port")}

        result = []
        for entry in shared.values():
            if not self.tofu.is_blocked(entry["peer_id"]):
                result.append(entry)
        self._send_control(tcp_addr, {"op": "pex_response", "peers": result[:PEX_MAX_SHARE]})

    def _ctl_pex_response(self, data, tcp_addr, peer_id):
        """Nhan danh sach peer. Chi tin day la GOI Y: danh tinh that duoc xac thuc
        khi nguoi dung ket noi (handshake)."""
        with self._misc_lock:
            asked_at = self.pex_waiting.pop(tcp_addr, 0)
        if time.time() - asked_at > PEX_WAIT:
            return      # minh khong hoi (hoac da qua lau) -> bo qua

        entries = data.get("peers")
        if not isinstance(entries, list):
            return

        with self.discovery_lock:
            known_ids = set(self.discovered_peers)

        new_count = 0
        for entry in entries[:PEX_MAX_SHARE]:
            if not isinstance(entry, dict):
                continue
            pid = entry.get("peer_id")
            uname = entry.get("username")
            ip = entry.get("ip")
            port = entry.get("port")

            if not isinstance(pid, str) or pid == self.my_id or pid in known_ids:
                continue
            if not isinstance(uname, str) or not _valid_ipv4(ip):
                continue
            if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
                continue
            if self.tofu.is_blocked(pid) or self._has_active_session(pid):
                continue

            key = f"{ip}:{port}"
            with self._misc_lock:
                if key not in self.suggested_peers:
                    new_count += 1
                self.suggested_peers[key] = {"peer_id": pid, "username": uname[:32],
                                             "ip": ip, "port": port, "from_peer": peer_id}
                while len(self.suggested_peers) > PEX_MAX_KEEP:
                    oldest = next(iter(self.suggested_peers))   # dict giu thu tu them vao
                    del self.suggested_peers[oldest]

        if new_count > 0:
            logger.info("[NODE] PEX: %d new suggested peer(s)", new_count)
            self._fire_callback(self.on_suggested_peers, self.get_suggested_peers())

    def _ctl_group_invite(self, data, tcp_addr, peer_id):
        """Co nguoi moi minh vao nhom. Chi nhan neu nguoi moi va minh deu nam trong danh sach."""
        group_id = data.get("gid")
        name = data.get("name")
        members = data.get("members")
        if not isinstance(group_id, str) or not isinstance(name, str):
            return
        if not isinstance(members, dict) or group_id == "" or len(group_id) > 16:
            return
        if len(members) > GROUP_MAX_MEMBERS:
            return

        clean = {}
        for pid, uname in members.items():
            if isinstance(pid, str) and isinstance(uname, str):
                clean[pid] = uname[:32]
        if peer_id == "" or peer_id not in clean or self.my_id not in clean:
            return

        name = name[:50]
        with self.groups_lock:
            old = self.groups.get(group_id)
            # Nhom da co thi chi thanh vien cu moi duoc sua (tranh bi chiem nhom)
            if old is not None and peer_id not in old["members"]:
                return
            self.groups[group_id] = {"name": name, "members": clean}

        self.history.save_group(group_id, name, clean)
        logger.info("[NODE] Joined group %s (%s)", group_id, name)
        self._fire_callback(self.on_group_update, group_id)

    def _ctl_group_msg(self, data, tcp_addr, peer_id):
        group_id = data.get("gid")
        text = data.get("text")
        if not isinstance(group_id, str) or not isinstance(text, str):
            return

        with self.groups_lock:
            group = self.groups.get(group_id)
            if group is None or peer_id not in group["members"]:
                return          # khong phai thanh vien -> bo
            sender_name = group["members"].get(peer_id, "Unknown")

        ts = data.get("ts")
        if not isinstance(ts, (int, float)) or isinstance(ts, bool):
            ts = time.time()

        self.history.add_message(peer_id, group_id, "in", sender_name, text, ts, "", "received")
        self._fire_callback(self.on_group_message, group_id, peer_id, sender_name, text)

    # --- doi khoa phien ---

    def _maybe_rekey(self, tcp_addr):
        """Ben chu dong doi khoa phien khi qua cu hoac da gui nhieu. Khoa moi duoc ma hoa
        bang public key cua ben kia, gui trong 1 goi dung khoa cu, roi moi chuyen sang khoa moi."""
        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            sock = self.peers.get(tcp_addr)
        if session is None or sock is None or session["state"] != "active":
            return
        if not session.get("is_initiator"):
            return      # chi 1 ben duoc doi khoa de khong dam nhau

        now = time.time()
        if now - session.get("last_file_time", 0) < FILE_QUIET_SECS:
            return      # dang truyen file: khoa doi giua chung se lam hong file

        too_old = now - session.get("key_time", now) > REKEY_INTERVAL
        too_many = session.get("sent_count", 0) >= REKEY_AFTER_MSGS
        if not too_old and not too_many:
            return

        try:
            peer_public_key = RSAUtils.load_public_key(session["public_key"])
            new_key = base64.urlsafe_b64encode(os.urandom(32))
            wrapped = RSAUtils.encrypt(peer_public_key, new_key).hex()
        except Exception as exc:
            logger.warning("[NODE] Rekey prepare failed for %s: %s", tcp_addr, exc)
            return

        body = CTL_PREFIX + json.dumps({"op": "rekey", "key": wrapped})
        lock = session.get("send_lock") or self._fallback_send_lock
        try:
            with lock:
                packet = self.protocol_handler.create_packet(
                    PacketType.MESSAGE, self.username, body, crypto=session.get("crypto"))
                sock.sendall(self.protocol_handler.serialize(packet))
                # Goi nay da gui xong bang khoa cu; tu day tro di dung khoa moi.
                # Giu khoa cu them REKEY_GRACE giay cho cac goi ben kia da gui truoc khi
                # ho nhan duoc khoa moi.
                session["old_crypto"] = session.get("crypto")
                session["old_crypto_until"] = time.time() + REKEY_GRACE
                session["crypto"] = CryptoHandler(key=new_key)
                session["session_key"] = new_key
                session["key_time"] = time.time()
                session["sent_count"] = 0
            logger.info("[NODE] Session key rotated with %s", tcp_addr)
        except OSError as exc:
            logger.error("[NODE] Rekey send failed: %s", exc)
            self._remove_peer(sock)

    def _handle_file_packet(self, packet, peer_socket):
        """Chuyen goi tin truyen file cho TransferManager (kem khoa phien de giai ma)."""
        if self.on_file_packet is None:
            return

        tcp_addr = self._get_tcp_addr(peer_socket)
        crypto = None
        sender_pid = ""
        if tcp_addr is not None:
            with self.peers_lock:
                session = self.peer_sessions.get(tcp_addr)
                if session is not None:
                    crypto = session.get("crypto")
                    sender_pid = session.get("peer_id") or ""
                    session["last_file_time"] = time.time()

        # Peer vua bi chan co the con goi tin nam trong bo dem, khong cho ghi vao may
        if sender_pid and self.tofu.is_blocked(sender_pid):
            logger.debug("[NODE] File packet dropped, %s is BLOCKED", sender_pid[:12])
            return

        self._fire_callback(self.on_file_packet, packet, crypto, sender_pid)

    # ------------------------------------------------------------------
    # Discovery (tim peer qua UDP)
    # ------------------------------------------------------------------

    @staticmethod
    def _discovered_identity_is_spoofed(peer_id, fingerprint, pub_key):
        """True neu peer_id hoac fingerprint khong khop voi public key.
        JWT chi chung minh 'ai ky', khong chung minh peer_id ghi trong goi la that,
        nen phai tinh lai tu public key de tranh gia mao."""
        if peer_id != generate_peer_id(pub_key):
            return True
        if fingerprint != generate_fingerprint(pub_key):
            return True
        return False

    def _handle_discovered_peer(self, packet, address):
        """DiscoveryService goi ham nay moi khi nhan duoc goi tin discovery hop le."""
        peer_ip = address[0]
        peer_id = packet.get("peer_id")
        token = packet.get("identity_token")
        pub_key = packet.get("public_key")
        fingerprint = packet.get("fingerprint")

        if not token or not pub_key:
            logger.warning("[DISCOVERY] Missing JWT or public key from %s", peer_ip)
            return

        claims = JWTHandler.verify_identity_token(token, pub_key)
        if claims is None:
            logger.warning("[DISCOVERY] Invalid JWT from %s", peer_ip)
            return

        # Thong tin trong JWT phai khop voi thong tin ghi ngoai goi tin
        if claims.get("fingerprint") != fingerprint:
            logger.warning("[DISCOVERY] Fingerprint mismatch from %s", peer_ip)
            return
        if claims.get("peer_id") != peer_id:
            logger.warning("[DISCOVERY] Peer ID mismatch from %s", peer_ip)
            return
        if not peer_id:
            return

        if self._discovered_identity_is_spoofed(peer_id, fingerprint, pub_key):
            logger.warning("[DISCOVERY] peer_id/fingerprint do not match key from %s", peer_ip)
            return

        peer_port = packet.get("port")
        if not isinstance(peer_port, int) or isinstance(peer_port, bool) or not 1 <= peer_port <= 65535:
            return

        tcp_address = f"{peer_ip}:{peer_port}"
        trust_state = self.tofu.verify_peer(peer_id, fingerprint)
        username = packet.get("username", "Unknown")
        now = time.time()

        # Chi goi callback SAU khi nha discovery_lock, neu khong de bi ket (deadlock)
        info_to_notify = None
        is_new = False

        with self.discovery_lock:
            info = self.discovered_peers.get(peer_id)

            if info is None:
                # Peer moi
                info = {
                    "username": username,
                    "name": username,
                    "ip": peer_ip,
                    "port": peer_port,
                    "tcp_address": tcp_address,
                    "status": "online",
                    "connected": False,
                    "peer_id": peer_id,
                    "last_seen": now,
                    "fingerprint": fingerprint,
                    "trust_state": trust_state,
                    "latency_ms": None,
                }
                self.discovered_peers[peer_id] = info
                info_to_notify = dict(info)
                is_new = True
            else:
                # Peer da biet: chi bao GUI khi co gi do thay doi that su,
                # con tin hieu dinh ky giong het nhau thi khong ve lai giao dien.
                changed = (info.get("status") != "online"
                           or info.get("trust_state") != trust_state
                           or info.get("fingerprint") != fingerprint
                           or info.get("username") != username
                           or info.get("ip") != peer_ip
                           or info.get("port") != peer_port)

                info["last_seen"] = now
                info["trust_state"] = trust_state
                info["fingerprint"] = fingerprint
                info["username"] = username
                info["name"] = username
                info["ip"] = peer_ip
                info["port"] = peer_port
                info["status"] = "online"
                # Dang ket noi thi giu dia chi that (cong tam thoi), khong ghi de
                if not info.get("connected"):
                    info["tcp_address"] = tcp_address

                if changed:
                    info_to_notify = dict(info)

        if is_new:
            if peer_id == self.my_id:
                logger.warning("[DISCOVERY] Peer %s has the same identity as us "
                               "(two instances sharing identity file?)", peer_id[:12])
            logger.info("[DISCOVERY] New peer: %s (%s)", peer_id[:12], username)

        if info_to_notify is not None:
            self._notify_peer(info_to_notify)
        self._maybe_ask_trust(peer_id, fingerprint, trust_state)

    def _cleanup_expired_peers(self):
        """Cu 5 giay kiem tra 1 lan: peer nao qua PEER_TIMEOUT giay
        khong phat tin hieu thi chuyen thanh 'offline'."""
        while self.is_running:
            now = time.time()
            vua_offline = []    # (peer_id, thong_tin)

            self.discovery.cleanup_expired_peers()

            with self.discovery_lock:
                for peer_id, peer in self.discovered_peers.items():
                    # Peer dang ket noi that thi khong coi la offline du khong con broadcast
                    if (peer["status"] == "online" and not peer.get("connected")
                            and now - peer["last_seen"] > PEER_TIMEOUT):
                        peer["status"] = "offline"
                        vua_offline.append((peer_id, dict(peer)))

            # Goi callback ngoai khoa
            for peer_id, info in vua_offline:
                self._notify_peer(info)

            time.sleep(5)

    def _sync_discovery_on_connect(self, peer_id, tcp_addr):
        """Khi phien thanh active: danh dau peer la connected trong discovered_peers (tao moi
        neu ket noi tay toi peer chua tim thay qua UDP), bao ChatController, va hoi nguoi dung
        neu peer la NEW / MISMATCH."""
        if not peer_id:
            return

        with self.peers_lock:
            session = self.peer_sessions.get(tcp_addr)
            username = (session.get("username") if session else None) or "Unknown"
            pub_key = session.get("public_key") if session else None
            listen_port = session.get("listen_port") if session else None

        host, _, port_text = tcp_addr.rpartition(":")
        if isinstance(listen_port, int) and not isinstance(listen_port, bool):
            port = listen_port
        else:
            port = int(port_text) if port_text.isdigit() else 0
        fingerprint = generate_fingerprint(pub_key) if pub_key else ""
        trust_state = self.tofu.verify_peer(peer_id, fingerprint)

        with self.discovery_lock:
            info = self.discovered_peers.get(peer_id)
            if info is None:
                info = {
                    "username": username, "name": username, "ip": host, "port": port,
                    "peer_id": peer_id, "fingerprint": fingerprint, "latency_ms": None,
                }
                self.discovered_peers[peer_id] = info
            else:
                if fingerprint:
                    info["fingerprint"] = fingerprint
                if username and username != "Unknown":
                    info["username"] = username
                    info["name"] = username
                if not info.get("ip"):
                    info["ip"] = host
                if not info.get("port") and port:
                    info["port"] = port
            info["tcp_address"] = tcp_addr
            info["connected"] = True
            info["status"] = "online"
            info["last_seen"] = time.time()
            info["trust_state"] = trust_state
            info_copy = dict(info)

        self._notify_peer(info_copy)
        self._maybe_ask_trust(peer_id, info_copy.get("fingerprint", fingerprint), trust_state)

    # ------------------------------------------------------------------
    # Them / xoa ket noi
    # ------------------------------------------------------------------

    def _register_peer(self, tcp_addr, sock, is_initiator):
        """Them ket noi moi vao peers/peer_sessions. False neu dia chi da ton tai."""
        with self.peers_lock:
            if tcp_addr in self.peers:
                return False

            self.peers[tcp_addr] = sock
            self.peer_sessions[tcp_addr] = {
                "state": "pending",         # pending -> (verifying) -> active
                "peer_id": None,            # dien khi bat tay
                "public_key": None,
                "session_key": None,
                "crypto": None,
                "username": None,
                "listen_port": None,
                "is_initiator": is_initiator,
                "expected_proof": None,     # dap an cua challenge dang cho
                "proof_to_send": None,      # (ben chu dong) tra loi challenge cua ben kia
                "send_lock": threading.Lock(),
                "sent_count": 0,            # so goi da gui tu lan doi khoa gan nhat
                "key_time": 0.0,            # luc dat khoa hien tai
                "latency_ms": None,
                "closing": False,           # True = chu dong ngat, khong tu noi lai
                "was_active": False,
                "last_file_time": 0.0,
                "old_crypto": None,         # khoa cu, giu tam sau khi doi khoa
                "old_crypto_until": 0.0,
            }
        return True

    def _remove_peer(self, peer_socket):
        """Dong socket va don sach moi thong tin lien quan.
        Neu day la ket noi minh chu dong tao, da tung active va bi rot ngoai y muon
        (mat mang, timeout...) thi len lich tu noi lai."""
        tcp_addr = self._get_tcp_addr(peer_socket)
        peer_id = None
        reconnect = False
        was_active_now = False

        with self.peers_lock:
            if tcp_addr is not None:
                session = self.peer_sessions.get(tcp_addr)
                if session is not None:
                    peer_id = session.get("peer_id")
                    was_active_now = session.get("state") == "active"
                    reconnect = (session.get("is_initiator", False)
                                 and session.get("was_active", False)
                                 and not session.get("closing", False))
                self.peers.pop(tcp_addr, None)
                self.peer_sessions.pop(tcp_addr, None)

        try:
            peer_socket.close()
        except OSError:
            pass

        # Khong tim thay dia chi nghia la da duoc go roi, khong lam gi them
        if tcp_addr is None:
            return

        with self._msg_rate_lock:
            self.msg_times.pop(tcp_addr, None)
        with self._misc_lock:
            self.pex_waiting.pop(tcp_addr, None)

        with self.discovery_lock:
            # Uu tien tim theo peer_id; neu chua bat tay xong (chua co peer_id)
            # thi tim theo tcp_address.
            target = None
            if peer_id:
                target = self.discovered_peers.get(peer_id)
            if target is None:
                for info in self.discovered_peers.values():
                    if info.get("tcp_address") == tcp_addr:
                        target = info
                        break

            # Ngat TCP khong co nghia la peer tat may: van 'online' cho den khi
            # _cleanup_expired_peers thay no ngung broadcast.
            info_copy = None
            if target is not None:
                target["connected"] = False
                target["latency_ms"] = None
                info_copy = dict(target)

        # Bao ChatController: peer nay khong con connected nua
        if info_copy is not None:
            self._notify_peer(info_copy)
        self._fire_callback(self.on_disconnect, tcp_addr)

        # Het phien active voi peer nay ma dang truyen file thi huy cac lan truyen do
        if was_active_now and peer_id and not self._has_active_session(peer_id):
            self._abort_transfers_of(peer_id)

        if reconnect and self.is_running:
            host, port_text = tcp_addr.rsplit(":", 1)
            self._schedule_reconnect(host, int(port_text), peer_id)

    def _drop_addr(self, tcp_addr):
        """Dong ket noi theo dia chi (dung khi khong co san socket)."""
        with self.peers_lock:
            sock = self.peers.get(tcp_addr)
        if sock is not None:
            self._remove_peer(sock)

    # ------------------------------------------------------------------
    # Tu ket noi lai
    # ------------------------------------------------------------------

    def _schedule_reconnect(self, host, port, peer_id):
        key = f"{host}:{port}"
        with self._misc_lock:
            if key in self.reconnecting:
                return
            self.reconnecting.add(key)
        logger.info("[NODE] Connection to %s lost, will try to reconnect", key)
        self._run_in_thread(self._reconnect_worker, "Reconnect-" + key,
                            args=(host, port, peer_id))

    def _reconnect_worker(self, host, port, peer_id):
        """Thu noi lai sau 3s, 10s, 30s. Dung som neu da co phien moi, peer bi chan hoac node tat."""
        key = f"{host}:{port}"
        try:
            for delay in RECONNECT_DELAYS:
                if not self._sleep_while_running(delay):
                    return
                if peer_id and (self._has_active_session(peer_id) or self.tofu.is_blocked(peer_id)):
                    return

                logger.info("[NODE] Reconnecting to %s ...", key)
                if self.connect_to_peer(host, port):
                    # Doi bat tay + xac thuc xong roi kiem tra
                    self._sleep_while_running(HANDSHAKE_TIMEOUT + 1)
                    if peer_id and self._has_active_session(peer_id):
                        return
            logger.warning("[NODE] Gave up reconnecting to %s", key)
            self._report_error(f"Không nối lại được với {key}")
        finally:
            with self._misc_lock:
                self.reconnecting.discard(key)

    # ------------------------------------------------------------------
    # Chan peer
    # ------------------------------------------------------------------

    def _is_ip_blocked(self, ip):
        """True neu co peer bi chan dang o dia chi ip nay (bo qua loopback de test nhieu node)."""
        if ip == "127.0.0.1":
            return False
        with self.discovery_lock:
            for peer_id, info in self.discovered_peers.items():
                if info.get("ip") == ip and self.tofu.is_blocked(peer_id):
                    return True
        return False

    def _disconnect_peer_id(self, peer_id):
        """Dong moi ket noi TCP cua dung peer_id."""
        with self.peers_lock:
            to_close = []
            for addr, sock in self.peers.items():
                session = self.peer_sessions.get(addr)
                if session is not None and session.get("peer_id") == peer_id:
                    session["closing"] = True   # bi chan thi khong tu noi lai
                    to_close.append(sock)

        for sock in to_close:
            logger.info("[NODE] Force-disconnecting blocked peer %s", peer_id[:12])
            self._remove_peer(sock)

    # ------------------------------------------------------------------
    # Ham tien ich
    # ------------------------------------------------------------------

    def _get_tcp_addr(self, peer_socket):
        """Tim khoa "IP:PORT" cua peer_socket, khong thay thi tra None."""
        with self.peers_lock:
            for addr, sock in self.peers.items():
                if sock is peer_socket:
                    return addr
        return None

    def _get_peer_id(self, peer_socket):
        """Ten cu cua _get_tcp_addr (cac test cu van goi)."""
        return self._get_tcp_addr(peer_socket)

    def _start_receive_thread(self, tcp_addr, sock):
        """Tao thread nhan goi tin cho ket noi moi."""
        # Bo cac thread da ket thuc de danh sach khong phinh mai
        self.receive_threads = [t for t in self.receive_threads if t.is_alive()]

        t = self._run_in_thread(self._receive_messages, "Recv-" + tcp_addr, args=(sock,))
        self.receive_threads.append(t)

    def _public_info(self, info):
        """Ban sao thong tin peer de dua cho ChatController (dam bao du 7 khoa da chot)."""
        result = dict(info)
        result["peer_id"] = info.get("peer_id", "")
        result["name"] = info.get("username") or info.get("name") or "Unknown"
        result["ip"] = info.get("ip", "")
        result["port"] = info.get("port", 0)
        result["fingerprint"] = info.get("fingerprint", "")
        result["trust_state"] = info.get("trust_state", "")
        result["connected"] = bool(info.get("connected"))
        return result

    def _notify_peer(self, info):
        """Bao ChatController: thong tin peer nay vua thay doi (tim thay, ket noi, ngat,
        doi trust_state, offline, do tre moi...)."""
        self._fire_callback(self.on_peer_discovered, self._public_info(info))

    def _report_error(self, message):
        """Bao loi cho ChatController (message viet de hien thang cho nguoi dung)."""
        self._fire_callback(self.on_error, message)

    def _refresh_trust(self, peer_id):
        """Cap nhat trust_state trong danh sach peer sau khi trust / block / unblock."""
        info_copy = None
        with self.discovery_lock:
            info = self.discovered_peers.get(peer_id)
            if info is not None:
                try:
                    info["trust_state"] = self.tofu.get_trust_state(peer_id)
                except Exception:
                    return
                info_copy = dict(info)
        if info_copy is not None:
            self._notify_peer(info_copy)

    def _maybe_ask_trust(self, peer_id, fingerprint, trust_state):
        """Peer NEW hoac MISMATCH thi bao ChatController de hoi nguoi dung
        (moi to hop peer_id + fingerprint + trang thai chi hoi 1 lan)."""
        state_text = str(trust_state).upper()
        if "NEW" not in state_text and "MISMATCH" not in state_text:
            return

        key = (peer_id, fingerprint, state_text)
        with self._misc_lock:
            if key in self.trust_prompted:
                return
            self.trust_prompted.add(key)
        self._fire_callback(self.on_trust_required, peer_id, fingerprint, trust_state)

    def _fire_callback(self, callback, *args):
        """Goi callback; neu da gan ui_root (customtkinter) thi day ve main thread
        bang ui_root.after(0, ...) de cap nhat UI an toan."""
        if callback is None:
            return

        def _invoke():
            try:
                callback(*args)
            except Exception as exc:
                logger.exception("[NODE] Callback error: %s", exc)

        ui_root = self._ui_root
        if ui_root is not None:
            try:
                if hasattr(ui_root, "winfo_exists") and not ui_root.winfo_exists():
                    return
                ui_root.after(0, _invoke)
                return
            except Exception as exc:
                logger.debug("[NODE] UI dispatch skipped (window closed?): %s", exc)
                return

        _invoke()
