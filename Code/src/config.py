"""Cau hinh dung chung cho toan bo ung dung chat LAN P2P.

Luu y: Tat ca thanh vien trong nhom phai giu giong nhau 2 gia tri
DISCOVERY_PORT va PROTOCOL_VERSION de cac may thay nhau va bat tay duoc.
"""

# ------------------------------------------------------------------
# Mang & cong ket noi
# ------------------------------------------------------------------

# Cong TCP mac dinh de P2PNode lang nghe ket noi chat/file
# (Neu macOS bao trung cong 5000 do AirPlay Receiver, co the doi sang 5050)
DEFAULT_LISTEN_PORT = 5000

# Cong UDP de tim peer trong mang LAN (tach biet voi dai cong TCP hay dung test)
DISCOVERY_PORT = 50000

# Thoi gian cho (giay) cua server_socket.accept() de vong lap kiem tra is_running
SOCKET_TIMEOUT = 1.0

# ------------------------------------------------------------------
# Discovery (tim peer & trang thai online/offline)
# ------------------------------------------------------------------

# Chu ky (giay) gui goi UDP broadcast bao minh dang online
PRESENCE_INTERVAL = 5

# Sau bao nhieu giay khong nhan duoc tin hieu broadcast thi coi la offline / xoa
# Nen lon hon it nhat 3 lan PRESENCE_INTERVAL de tranh nhap nhay do rot goi Wi-Fi
PEER_TIMEOUT = 20

# ------------------------------------------------------------------
# Giao thuc & gioi han goi tin
# ------------------------------------------------------------------

# Phien ban giao thuc kiem tra luc handshake (khac gia tri se bi tu choi ket noi)
PROTOCOL_VERSION = "1.0"

# Kich thuoc toi da 1 goi tin sau khi JSON + ma hoa (bytes)
# Voi 65536 (64 KB), cong thuc trong node.py se chon FILE_CHUNK_SIZE = 16384 (16 KB),
# sau khi base64 + ma hoa van nam an toan duoi nguong 64 KB.
MAX_PACKET_SIZE = 65536
