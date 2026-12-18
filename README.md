# P2PChat – Dự án Chat P2P

Ứng dụng chat ngang hàng (peer-to-peer) chạy trong mạng LAN, không cần server trung tâm. Tin nhắn và file đều được mã hóa, giao diện đồ họa viết bằng CustomTkinter.

## 1. Thông tin nhóm

| Thông tin | Chi tiết |
| --- | --- |
| Lớp | 012012301309 |
| Nhóm | Group 09 – UDM08 |
| Ngôn ngữ | Python 3.13+ |
| Mô hình | Peer-to-Peer, không có server trung tâm |
| Nền tảng | Windows 10/11 |

**Thành viên**

| STT | MSSV | Họ và tên |
| --- | --- | --- |
| 1 | 070204000040 | Trần Lê Minh |
| 2 | 052207011695 | Ngô Tấn Tài |
| 3 | 066207016352 | Huỳnh Tuấn Kiệt |
| 4 | 080205006582 | Huỳnh Minh Thiện |
| 5 | 075206004927 | Kiều Minh Tiến |

## 2. Giới thiệu

Các máy tính trong cùng mạng LAN tự tìm thấy nhau qua UDP broadcast, sau đó kết nối trực tiếp với nhau qua TCP để nhắn tin và gửi file. Mỗi máy vừa đóng vai trò client, vừa đóng vai trò server nên không cần máy chủ trung gian.

## 3. Chức năng

**Kết nối mạng**

- Tự động tìm các máy khác trong LAN bằng UDP broadcast (5 giây một lần)
- Kết nối TCP trực tiếp giữa hai máy
- Kết nối thủ công bằng cách nhập IP và Port
- Mỗi kết nối chạy trên một thread riêng nên giao diện không bị đơ

**Bảo mật**

- RSA-2048 để trao đổi khóa khi bắt đầu kết nối
- Fernet (AES-128) để mã hóa toàn bộ tin nhắn và file trong phiên chat
- JWT để xác thực gói UDP discovery, chống giả mạo danh tính
- TOFU (Trust On First Use): lưu fingerprint của peer ở lần gặp đầu, cảnh báo nếu key thay đổi
- Chống replay attack: ghi nhớ `message_id` đã nhận và bỏ qua tin nhắn quá 5 phút

**Gửi file**

- Hỗ trợ các định dạng PDF, DOCX, TXT, PNG, JPG, JPEG, ZIP
- Dung lượng tối đa 10 MB
- Kiểm tra toàn vẹn bằng SHA-256 sau khi nhận xong
- File nhận được lưu vào thư mục `downloads`

**Giao diện**

- Danh sách peer ở thanh bên, tự cập nhật
- Khung chat có bong bóng tin nhắn trái/phải kèm thời gian
- Lịch sử chat được lưu và tải lại khi mở ứng dụng

## 4. Công nghệ sử dụng

- Python 3.13+
- `socket`, `threading` (TCP, UDP, đa luồng)
- CustomTkinter (giao diện)
- `cryptography` (RSA, Fernet)
- PyJWT (JWT RS256)
- `pytest` (kiểm thử)

## 5. Cấu trúc thư mục

```
.
├── Code/P2PChat
│   ├── src
│   │   ├── main.py          # điểm khởi chạy
│   │   ├── config.py        # cấu hình chung (port, giới hạn file, timeout)
│   │   ├── gui/             # giao diện
│   │   ├── controllers/     # cầu nối giữa giao diện và tầng mạng
│   │   ├── network/         # TCP node, UDP discovery, truyền file
│   │   ├── message/         # định dạng và đóng gói tin
│   │   ├── security/        # RSA, Fernet, JWT
│   │   ├── trust/           # TOFU, danh sách peer tin cậy
│   │   ├── identity/        # khóa và định danh của máy
│   │   └── storage/         # danh bạ, lịch sử chat
│   ├── tests                # unit test
│   └── pytest.ini
├── DOCX                     # báo cáo
├── PPTX                     # slide thuyết trình
├── Extra                    # tài liệu bổ sung
├── requirements.txt
└── README.md
```

## 6. Cài đặt

Yêu cầu: Python 3.13 trở lên, Windows 10/11.

Nếu chỉ cần chạy ứng dụng, cài tối thiểu:

```bash
pip install customtkinter cryptography PyJWT pywinstyles
```

`pywinstyles` chỉ dùng để sửa lỗi chớp màn hình đen khi đổi kích thước cửa sổ trên Windows. Thiếu thư viện này ứng dụng vẫn chạy bình thường.

