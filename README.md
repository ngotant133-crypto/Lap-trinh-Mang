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
| 6 | 066206017698 | Nguyễn Trung Nguyên|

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
├── Code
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

## 6. Nguyên tắc Pull, Branch, Commit và Push

**Khi Pull**

- Luôn `git pull` (khuyến khích `git pull --rebase`) trước khi bắt đầu code và trước khi push để cập nhật code mới nhất, hạn chế conflict.
- Nếu có conflict, giải quyết xong phải chạy thử lại chương trình rồi mới commit tiếp.

**Khi tạo Branch (Nhánh riêng)**

- Không code tính năng mới trực tiếp trên `main`; mỗi nhiệm vụ/chức năng tạo một nhánh riêng từ `main` mới nhất:
  ```bash
  git checkout main
  git pull origin main
  git checkout -b feat/controller
  ```
- Đặt tên nhánh bằng tiếng Anh theo mẫu `<type>/<module-or-feature>` (chữ thường, ngăn cách bằng `-`):
  - `feat/` thêm chức năng hoặc module mới (ví dụ: `feat/controller`, `feat/gui`, `feat/discovery`)
  - `fix/` sửa lỗi (ví dụ: `fix/file-transfer`)
  - `docs/` cập nhật tài liệu (ví dụ: `docs/readme`)
  - `refactor/` tối ưu hoặc sắp xếp lại code (ví dụ: `refactor/network-node`)
  - `test/` thêm hoặc sửa unit test (ví dụ: `test/jwt-auth`)

**Khi Commit**

- Kiểm tra `git status` và `git diff` trước khi commit để tránh đẩy nhầm file tạm, file khóa (`*.pem`, `*.key`, `.env`) hoặc thư mục `downloads/`.
- Chia commit nhỏ, mỗi commit chỉ làm một việc rõ ràng; đảm bảo code chạy được trước khi commit.
- Đặt tên commit theo mẫu `<loại>: <mô tả ngắn>`:
  - `feat:` thêm chức năng mới
  - `fix:` sửa lỗi
  - `docs:` cập nhật tài liệu
  - `refactor:` chỉnh sửa, tối ưu code không đổi tính năng
  - `test:` thêm hoặc sửa unit test

**Khi Push**

- Không push thẳng lên `main`; push lên nhánh riêng của mình:
  ```bash
  git push -u origin feat/controller
  ```
- Trước khi push (hoặc trước khi tạo Pull Request), đồng bộ lại `main` mới nhất vào nhánh đang làm để tự xử lý conflict trước.
- Sau khi push xong, tạo Pull Request (PR) trên GitHub để ít nhất một thành viên khác xem qua rồi mới merge vào `main`; sau khi merge xong có thể xóa nhánh cũ cho gọn.



