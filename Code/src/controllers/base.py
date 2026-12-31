class BaseController:
    """Shared helper for sub-controllers to access the node and emit errors."""

    def __init__(self, get_node, emit):
        self._get_node = get_node
        self._emit = emit

    def _require_node(self):
        node = self._get_node()
        if node is None:
            self._emit("on_error", "P2PNode is not initialized.")
            return None
        return node
