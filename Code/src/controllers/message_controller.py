from .base import BaseController


class MessageController(BaseController):
    """Handles sending and receiving chat text messages."""

    def send_message(self, peer_id, text):
        node = self._require_node()
        if node is None:
            return False
        if not peer_id:
            self._emit("on_error", "No peer selected.")
            return False
        clean_text = (text or "").strip()
        if not clean_text:
            return False
        return node.send_message(peer_id, clean_text)

    def handle_message_received(self, peer_id, text, timestamp):
        self._emit("on_message_received", peer_id, text, timestamp)
