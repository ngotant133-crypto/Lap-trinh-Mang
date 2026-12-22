"""Dich vu tim peer trong mang LAN bang UDP broadcast."""

import json
import logging
import socket
import threading
import time
import uuid

from security.jwt_handler import JWTHandler
from config import DISCOVERY_PORT, PEER_TIMEOUT, PRESENCE_INTERVAL

logger = logging.getLogger(__name__)


DISCOVERY = "discovery"
DISCOVERY_RESPONSE = "discovery_response"


class DiscoveryService:

    # Sau bao nhieu giay thi ky lai token (nho hon thoi han that cua JWT)
    _TOKEN_REFRESH_SECS = 600

    def __init__(self, username, listen_port, peer_id, fingerprint,
                 public_key_pem, private_key_pem):
        self.username = username
        self.listen_port = listen_port
        self.peer_id = peer_id
        self.fingerprint = fingerprint
        self.public_key_pem = public_key_pem
        self.private_key_pem = private_key_pem

        # Dung de nhan ra goi tin do chinh minh gui (broadcast se doi lai cho minh).
        # Kem peer_id + ma ngau nhien de 2 may trong LAN trung username/port van thay nhau.
        short_id = str(peer_id)[:8] if peer_id else "unknown"
        self.instance_id = f"{username}-{listen_port}-{short_id}-{uuid.uuid4().hex[:6]}"

        self.running = False

        self._lock = threading.RLock()
        self._listen_sock = None    # socket nghe, bind vao DISCOVERY_PORT
        self._socket = None         # socket gui broadcast (cac test gan socket gia vao day)

        self._listener_thread = None
        self._broadcast_thread = None

        # Luu token JWT da ky de dung lai
        self._cached_token = ""
        self._token_created_at = 0.0

        # Danh sach peer ben trong service nay (chu yeu cho test,
        # danh sach chinh nam o P2PNode.discovered_peers)
        self.nearby_peers = {}

        # P2PNode gan ham nay de duoc bao khi tim thay peer
        self.on_peer_found = None

    # ------------------------------------------------------------------
    # Bat / tat service
    # ------------------------------------------------------------------

    def start(self):
        """Mo socket va chay 2 thread: mot de nghe, mot de broadcast."""
        if self.running:
            return

        listen_sock = None
        send_sock = None
        try:
            # Socket nghe
            listen_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            listen_sock.settimeout(1.0)   # de vong lap con kiem tra self.running
            listen_sock.bind(("", DISCOVERY_PORT))

            # Socket gui (phai bat SO_BROADCAST thi moi gui duoc broadcast)
            send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            send_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            for sock in (listen_sock, send_sock):
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            raise

        self._listen_sock = listen_sock
        self._socket = send_sock
        self.running = True

        self._listener_thread = threading.Thread(
            target=self._listen_loop, name="DiscoveryListener", daemon=True)
        self._broadcast_thread = threading.Thread(
            target=self._broadcast_loop, name="DiscoveryBroadcast", daemon=True)
        self._listener_thread.start()
        self._broadcast_thread.start()

        logger.info("[DISCOVERY] Started on UDP port %d", DISCOVERY_PORT)

    def stop(self):
        """Dung 2 thread va dong socket."""
        self.running = False

        for sock in (self._listen_sock, self._socket):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self._listen_sock = None
        self._socket = None

        for t in (self._listener_thread, self._broadcast_thread):
            if t is not None and t.is_alive():
                t.join(timeout=2)

        logger.info("[DISCOVERY] Stopped")

    def discover(self):
        """Gui 1 goi broadcast len LAN."""
        sock = self._socket
        if sock is None:
            return

        packet = self._make_discovery_packet(DISCOVERY)
        data = json.dumps(packet).encode("utf-8")
        try:
            sock.sendto(data, ("255.255.255.255", DISCOVERY_PORT))
        except OSError as exc:
            logger.warning("[DISCOVERY] Broadcast failed: %s", exc)

    def _broadcast_loop(self):
        """Gui broadcast, doi PRESENCE_INTERVAL giay, lap lai."""
        while self.running:
            self.discover()

            # Cho tung 0.1 giay de khi stop() thi thoat nhanh
            da_cho = 0.0
            while self.running and da_cho < PRESENCE_INTERVAL:
                time.sleep(0.1)
                da_cho += 0.1

    def _listen_loop(self):
        """Nhan goi tin UDP va chuyen cho _handle_packet."""
        while self.running:
            sock = self._listen_sock
            if sock is None:
                break

            try:
                data, address = sock.recvfrom(8192)
            except socket.timeout:
                continue
            except OSError:
                # Socket bi dong khi dang stop() thi thoat
                if not self.running:
                    break
                continue

            # Chuyen bytes -> dict. Goi tin rac thi bo qua.
            try:
                packet = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue

            # JSON hop le nhung khong phai dict (vi du "123" hoac "[1,2]") thi bo qua
            if not isinstance(packet, dict):
                continue

            self._handle_packet(packet, address)

    def _handle_packet(self, packet, address):
        """Xu ly 1 goi tin discovery vua nhan."""
        ptype = packet.get("type")
        if ptype != DISCOVERY and ptype != DISCOVERY_RESPONSE:
            return

        # Bo qua goi tin do chinh minh gui
        if packet.get("instance_id") == self.instance_id:
            return

        logger.debug("[DISCOVERY] %s from %s", ptype, packet.get("username"))

        self.update_peer_registry(packet, address)
        self._notify(packet, address)

        # Neu nguoi ta hoi (DISCOVERY) thi minh tra loi lai
        if ptype == DISCOVERY:
            self._send_response(address[0])

    def _notify(self, packet, address):
        """Bao cho P2PNode biet co peer moi (neu da dang ky ham)."""
        if self.on_peer_found is None:
            return
        try:
            self.on_peer_found(packet, address)
        except Exception as exc:   # loi o ham ben ngoai khong duoc lam chet thread nghe
            logger.exception("[DISCOVERY] on_peer_found error: %s", exc)

    def _send_response(self, peer_ip):
        """Gui goi tin tra loi toi (peer_ip, DISCOVERY_PORT).

        peer_ip co the la chuoi IP hoac tuple (ip, port) - lay phan tu dau.
        """
        sock = self._socket
        if sock is None:
            return

        if isinstance(peer_ip, tuple):
            peer_ip = peer_ip[0]

        packet = self._make_discovery_packet(DISCOVERY_RESPONSE)
        data = json.dumps(packet).encode("utf-8")
        try:
            sock.sendto(data, (peer_ip, DISCOVERY_PORT))
        except OSError as exc:
            logger.debug("[DISCOVERY] Send response error: %s", exc)

    def _get_or_refresh_token(self):
        """Tra ve token JWT. Chi ky lai neu chua co hoac da qua _TOKEN_REFRESH_SECS giay."""
        with self._lock:
            now = time.time()
            het_han = now - self._token_created_at > self._TOKEN_REFRESH_SECS

            if self._cached_token == "" or het_han:
                self._cached_token = JWTHandler.create_identity_token(
                    peer_id=self.peer_id,
                    username=self.username,
                    fingerprint=self.fingerprint,
                    private_key_pem=self.private_key_pem,
                )
                self._token_created_at = now

            return self._cached_token

    def _make_discovery_packet(self, packet_type):
        """Tao dict goi tin de gui (DISCOVERY hoac DISCOVERY_RESPONSE)."""
        return {
            "type": packet_type,
            "instance_id": self.instance_id,
            "peer_id": self.peer_id,
            "username": self.username,
            "fingerprint": self.fingerprint,
            "public_key": self.public_key_pem,
            "identity_token": self._get_or_refresh_token(),
            "port": self.listen_port,
            "status": "online",
            "timestamp": time.time(),
        }

    def update_peer_registry(self, packet, address):
        """Luu/cap nhat thong tin peer vua nhan duoc vao nearby_peers."""
        peer_id = packet.get("peer_id")
        if not peer_id:
            return

        port = packet.get("port")
        username = packet.get("username") or "Unknown"

        with self._lock:
            self.nearby_peers[peer_id] = {
                "peer_id": peer_id,
                "name": username,
                "username": username,
                "fingerprint": packet.get("fingerprint", ""),
                "ip": address[0],
                "port": port,
                "tcp_port": port,
                "status": packet.get("status", "online"),
                "last_seen": time.time(),
            }

    def get_nearby_peers(self):
        """Tra ve ban sao cua nearby_peers."""
        with self._lock:
            return dict(self.nearby_peers)

    def cleanup_expired_peers(self):
        """Xoa cac peer qua PEER_TIMEOUT giay khong thay phat tin hieu."""
        now = time.time()
        with self._lock:
            het_han = [
                peer_id
                for peer_id, info in self.nearby_peers.items()
                if now - info["last_seen"] > PEER_TIMEOUT
            ]
            for peer_id in het_han:
                del self.nearby_peers[peer_id]
