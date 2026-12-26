import os
from .base import BaseController


class FileController(BaseController):
    """Handles file sending, transfer cancellation, and progress callbacks."""

    def send_file(self, peer_id, filepath):
        node = self._require_node()
        if node is None:
            return None
        if not peer_id:
            self._emit("on_error", "No peer selected.")
            return None
        if not filepath or not os.path.isfile(filepath):
            self._emit("on_error", f"File not found: {filepath}")
            return None
        return node.send_file(peer_id, filepath)

    def cancel_transfer(self, transfer_id):
        node = self._require_node()
        if node is not None and transfer_id:
            node.cancel_transfer(transfer_id)

    def handle_transfer_progress(self, transfer_id, percent):
        self._emit("on_transfer_progress", transfer_id, percent)

    def handle_transfer_complete(self, transfer_id, filepath, success):
        self._emit("on_transfer_complete", transfer_id, filepath, success)
