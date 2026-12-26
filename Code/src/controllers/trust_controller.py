from .base import BaseController


class TrustController(BaseController):
    """Handles TOFU trust/block actions and verification prompts."""

    def trust_peer(self, peer_id):
        node = self._require_node()
        if node is not None and peer_id:
            node.trust_peer(peer_id)

    def block_peer(self, peer_id):
        node = self._require_node()
        if node is not None and peer_id:
            node.block_peer(peer_id)

    def handle_trust_required(self, peer_id, fingerprint, state):
        self._emit("on_trust_required", peer_id, fingerprint, state)
