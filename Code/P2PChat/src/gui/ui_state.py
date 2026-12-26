class UIState:

    # các trạng thái Trust hợp lệ
    TRUST_STATES = {
        "NEW",
        "TRUSTED",
        "VERIFIED",
        "MISMATCH",
        "BLOCKED"
    }

    def __init__(self):

        # peer đang được mở trong cửa sổ chat
        self.current_peer_id = None

        # danh sách các peer đã được thêm vào
        self.peers = {}

        # lịch sử tin nhắn theo peer_id
        self.messages = {}

        # trạng thái kết nối mạng
        self.connection_status = "DISCONNECTED"

        # trạng thái truyền trust của từng peer
        self.trust_status = {}

        #trạng thái truyền file
        self.transfers = {}

    # PEER

    def add_peer(self, peer_id, peer_info):

        if not peer_id:
            raise ValueError("peer_id không được để trống")

        self.peers[peer_id] = peer_info

    def get_peer(self, peer_id):
        return self.peers.get(peer_id)

    def get_peers(self):
        # trả về bản sao để tránh sửa trực tiếp
        return self.peers.copy()

    def set_current_peer(self, peer_id):
        if peer_id is not None and peer_id not in self.peers:
            raise ValueError("Peer chưa tồn tại trong UIState")

        self.current_peer_id = peer_id

    # message

    def add_message(self, peer_id, message):
        if not peer_id:
            raise ValueError("peer_id không được để trống")

        if peer_id not in self.messages:
            self.messages[peer_id] = []

        self.messages[peer_id].append(message)

    def get_message(self, peer_id):
        # trả về gui chỉ đọc dữ liệu
        return tuple(self.messages.get(peer_id, []))

    # connection

    def set_connection_status(self, status):
        status = str(status).strip().upper()

        if not status:
            raise ValueError("Trạng thái kết nối không hợp lệ")

        self.connection_status = status

    # trust

    def update_trust_status(self, peer_id, status):
        status = str(status).strip().upper()

        if status not in self.TRUST_STATES:
            raise ValueError(f"Trust status không hợp lệ: {status}")

        self.trust_status[peer_id] = status

    def update_trust(self, peer_id, status):
        self.update_trust_status(peer_id, status)

    def get_trust_status(self, peer_id):
        return self.trust_status.get(peer_id, "NEW")

    # file transfer

    def update_transfer(self, transfer_id, transfer_info):
        if not transfer_id:
            raise ValueError("transfer_id không được để trống")

        self.transfers[transfer_id] = transfer_info

    def get_transfer(self, transfer_id=None):
        if transfer_id is None:
            return self.transfers.copy()
        return self.transfers.get(transfer_id)