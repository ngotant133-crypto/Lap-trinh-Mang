from .base import BaseController


class ConnectionController(BaseController):
    """Handles node lifecycle, LAN discovery events, and peer connections."""

    def __init__(self, get_node, emit):
        super().__init__(get_node, emit)
        self.peers = {}

    def start(self):
        node = self._require_node()
        if node is not None:
            node.start()

    def stop(self):
        node = self._require_node()
        if node is not None:
            node.stop()

    def connect(self, ip, port):
        node = self._require_node()
        if node is None:
            return False
        ip = (ip or "").strip()
        if not ip:
            self._emit("on_error", "IP address cannot be empty.")
            return False
        try:
            port_num = int(port)
        except (TypeError, ValueError):
            self._emit("on_error", "Port must be a valid integer.")
            return False
        if not (1 <= port_num <= 65535):
            self._emit("on_error", "Port must be between 1 and 65535.")
            return False
        return node.connect(ip, port_num)

    def disconnect(self, peer_id):
        node = self._require_node()
        if node is not None and peer_id:
            node.disconnect(peer_id)

    def get_local_peer_id(self):
        node = self._get_node()
        return node.get_local_peer_id() if node is not None else ""

    def get_local_fingerprint(self):
        node = self._get_node()
        return node.get_local_fingerprint() if node is not None else ""

    def handle_peer_discovered(self, peer_info):
        peer_id = peer_info.get("peer_id") if isinstance(peer_info, dict) else None
        if peer_id:
            self.peers[peer_id] = peer_info
        self._emit("on_peer_discovered", peer_info)
