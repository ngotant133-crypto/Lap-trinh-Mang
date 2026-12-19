class ChatController:
    """Thin bridge between the GUI and P2PNode."""

    def __init__(
        self,
        node_cls=None,
        schedule_gui=None,
        on_peer_discovered=None,
        on_message_received=None,
        on_transfer_progress=None,
        on_transfer_complete=None,
        on_trust_required=None,
        on_error=None,
    ):
        # Wrap GUI callbacks with schedule_gui (e.g. app.after(0, ...)) for CustomTkinter thread safety.
        self._schedule = schedule_gui or (lambda fn: fn())
        self._ui_callbacks = {
            "on_peer_discovered": on_peer_discovered,
            "on_message_received": on_message_received,
            "on_transfer_progress": on_transfer_progress,
            "on_transfer_complete": on_transfer_complete,
            "on_trust_required": on_trust_required,
            "on_error": on_error,
        }

        self.node = (
            node_cls(
                on_peer_discovered=lambda p: self._emit("on_peer_discovered", p),
                on_message_received=lambda pid, txt, ts: self._emit("on_message_received", pid, txt, ts),
                on_transfer_progress=lambda tid, pct: self._emit("on_transfer_progress", tid, pct),
                on_transfer_complete=lambda tid, path, ok: self._emit("on_transfer_complete", tid, path, ok),
                on_trust_required=lambda pid, fp, st: self._emit("on_trust_required", pid, fp, st),
                on_error=lambda msg: self._emit("on_error", msg),
            )
            if node_cls
            else None
        )

    def _emit(self, name, *args):
        cb = self._ui_callbacks.get(name)
        if cb:
            self._schedule(lambda: cb(*args))

    def start(self):
        self.node.start()

    def stop(self):
        self.node.stop()

    def connect(self, ip, port):
        return self.node.connect(ip, int(port))

    def disconnect(self, peer_id):
        self.node.disconnect(peer_id)

    def send_message(self, peer_id, text):
        text = text.strip()
        if not text:
            return False
        return self.node.send_message(peer_id, text)

    def send_file(self, peer_id, filepath):
        return self.node.send_file(peer_id, filepath)

    def cancel_transfer(self, transfer_id):
        self.node.cancel_transfer(transfer_id)

    def trust_peer(self, peer_id):
        self.node.trust_peer(peer_id)

    def block_peer(self, peer_id):
        self.node.block_peer(peer_id)

    def get_local_peer_id(self):
        return self.node.get_local_peer_id()

    def get_local_fingerprint(self):
        return self.node.get_local_fingerprint()
