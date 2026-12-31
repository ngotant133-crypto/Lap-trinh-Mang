from .connection_controller import ConnectionController
from .file_controller import FileController
from .message_controller import MessageController
from .trust_controller import TrustController


class ChatController:
    """Facade wiring GUI callbacks and modular sub-controllers to P2PNode."""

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

        self.node = None
        self.connection = ConnectionController(self._get_node, self._emit)
        self.messaging = MessageController(self._get_node, self._emit)
        self.files = FileController(self._get_node, self._emit)
        self.trust = TrustController(self._get_node, self._emit)

        if node_cls is not None:
            self.node = node_cls(
                on_peer_discovered=self.connection.handle_peer_discovered,
                on_message_received=self.messaging.handle_message_received,
                on_transfer_progress=self.files.handle_transfer_progress,
                on_transfer_complete=self.files.handle_transfer_complete,
                on_trust_required=self.trust.handle_trust_required,
                on_error=self._handle_error,
            )

    def _get_node(self):
        return self.node

    def _handle_error(self, message):
        self._emit("on_error", message)

    def _emit(self, name, *args):
        cb = self._ui_callbacks.get(name)
        if cb:
            self._schedule(lambda: cb(*args))

    # Connection & lifecycle
    def start(self):
        self.connection.start()

    def stop(self):
        self.connection.stop()

    def connect(self, ip, port):
        return self.connection.connect(ip, port)

    def disconnect(self, peer_id):
        self.connection.disconnect(peer_id)

    def get_local_peer_id(self):
        return self.connection.get_local_peer_id()

    def get_local_fingerprint(self):
        return self.connection.get_local_fingerprint()

    # Messaging
    def send_message(self, peer_id, text):
        return self.messaging.send_message(peer_id, text)

    # File transfer
    def send_file(self, peer_id, filepath):
        return self.files.send_file(peer_id, filepath)

    def cancel_transfer(self, transfer_id):
        self.files.cancel_transfer(transfer_id)

    # Trust / TOFU
    def trust_peer(self, peer_id):
        self.trust.trust_peer(peer_id)

    def block_peer(self, peer_id):
        self.trust.block_peer(peer_id)
