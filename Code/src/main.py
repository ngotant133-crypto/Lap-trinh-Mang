"""Diem khoi chay ung dung chat LAN P2P (customtkinter + P2PNode).

Dat file nay o thu muc goc cua project (cung cap voi config.py va folder network/).

Cach chay:
    python main.py                              # cong mac dinh trong config.py
    python main.py 5001                         # chay o cong 5001 (tien test 2 cua so tren 1 may)
    python main.py 5001 Alice                   # cong 5001, ten hien thi Alice
    python main.py --port 5001 --name Alice --host 0.0.0.0

Luu y:
    TempChatController ben duoi la giao dien customtkinter toi gian trien khai day du
    11 ham + 6 callback da chot voi ChatController de ban test P2PNode ngay lap tuc.
    Khi thanh vien khac code xong ChatController that, chi can thay khoi khoi tao
    controller trong ham main().
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

from config import DEFAULT_LISTEN_PORT
from network.node import P2PNode

logger = logging.getLogger(__name__)


class TempChatController:
    """Controller + giao dien customtkinter tam thoi de test day du interface cua P2PNode."""

    def __init__(self, app, port, username, host="0.0.0.0"):
        self.app = app
        self.host = host
        self.port = port
        self.username = username

        # Trang thai UI
        self.peers = {}                # peer_id -> peer_info dict
        self.peer_buttons = {}         # peer_id -> CTkButton
        self.messages = {}             # peer_id -> list[str]
        self.unread_counts = {}        # peer_id -> int
        self.selected_peer_id = None
        self.active_transfer_id = None
        self._closing = False

        self._build_ui()

        # Khoi tao P2PNode va truyen du 6 callback da chot.
        # Truyen ui_root=app de moi callback tu day ve main thread cua customtkinter.
        self.node = P2PNode(
            host=self.host,
            port=self.port,
            username=self.username,
            ui_root=self.app,
            on_peer_discovered=self.on_peer_discovered,
            on_message_received=self.on_message_received,
            on_transfer_progress=self.on_transfer_progress,
            on_transfer_complete=self.on_transfer_complete,
            on_trust_required=self.on_trust_required,
            on_error=self.on_error,
        )

    # ------------------------------------------------------------------
    # Xay dung giao dien customtkinter
    # ------------------------------------------------------------------

    def _build_ui(self):
        self.app.title(f"P2P LAN Chat — {self.username} (port {self.port})")
        self.app.geometry("980x640")
        self.app.minsize(760, 500)
        self.app.grid_columnconfigure(1, weight=1)
        self.app.grid_rowconfigure(1, weight=1)

        # --- Thanh tren cung: thong tin node & ket noi thu cong ---
        top_frame = ctk.CTkFrame(self.app, corner_radius=8)
        top_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 5))
        top_frame.grid_columnconfigure(0, weight=1)

        self.info_label = ctk.CTkLabel(
            top_frame,
            text=f"Đang khởi tạo... | Tên: {self.username} | Cổng: {self.port}",
            anchor="w",
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.info_label.grid(row=0, column=0, sticky="ew", padx=12, pady=8)

        connect_box = ctk.CTkFrame(top_frame, fg_color="transparent")
        connect_box.grid(row=0, column=1, sticky="e", padx=8, pady=6)

        self.ip_entry = ctk.CTkEntry(connect_box, width=125, placeholder_text="IP (vd 127.0.0.1)")
        self.ip_entry.insert(0, "127.0.0.1")
        self.ip_entry.pack(side="left", padx=3)

        self.port_entry = ctk.CTkEntry(connect_box, width=70, placeholder_text="Port")
        self.port_entry.pack(side="left", padx=3)

        ctk.CTkButton(
            connect_box, text="Kết nối", width=78, command=self._on_manual_connect
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            connect_box, text="Quét LAN", width=78, command=self._on_scan_lan
        ).pack(side="left", padx=3)

        # --- Cot trai: danh sach peer ---
        left_frame = ctk.CTkFrame(self.app, width=265, corner_radius=8)
        left_frame.grid(row=1, column=0, sticky="nsew", padx=(10, 5), pady=5)
        left_frame.grid_propagate(False)
        left_frame.grid_rowconfigure(1, weight=1)
        left_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            left_frame,
            text="Danh sách Peer",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        self.peer_list_frame = ctk.CTkScrollableFrame(left_frame, corner_radius=6)
        self.peer_list_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.peer_list_frame.grid_columnconfigure(0, weight=1)

        self.empty_peer_label = ctk.CTkLabel(
            self.peer_list_frame,
            text="Chưa thấy peer nào.\nBấm 'Quét LAN' hoặc nhập IP:Port.",
            text_color="gray",
            justify="center",
        )
        self.empty_peer_label.grid(row=0, column=0, pady=24, padx=8)

        # --- Cot phai: khung chat ---
        right_frame = ctk.CTkFrame(self.app, corner_radius=8)
        right_frame.grid(row=1, column=1, sticky="nsew", padx=(5, 10), pady=5)
        right_frame.grid_rowconfigure(1, weight=1)
        right_frame.grid_columnconfigure(0, weight=1)

        # Header cua peer dang chon
        header_frame = ctk.CTkFrame(right_frame, fg_color="transparent")
        header_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        header_frame.grid_columnconfigure(0, weight=1)

        self.chat_header_label = ctk.CTkLabel(
            header_frame,
            text="Chọn một peer bên trái để bắt đầu chat",
            anchor="w",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.chat_header_label.grid(row=0, column=0, sticky="ew")

        actions_frame = ctk.CTkFrame(header_frame, fg_color="transparent")
        actions_frame.grid(row=0, column=1, sticky="e")

        self.btn_trust = ctk.CTkButton(
            actions_frame, text="Tin cậy", width=68, fg_color="#2e7d32",
            hover_color="#1b5e20", command=self._on_trust_selected,
        )
        self.btn_trust.pack(side="left", padx=2)

        self.btn_block = ctk.CTkButton(
            actions_frame, text="Chặn", width=60, fg_color="#c62828",
            hover_color="#8e0000", command=self._on_block_selected,
        )
        self.btn_block.pack(side="left", padx=2)

        self.btn_disconnect = ctk.CTkButton(
            actions_frame, text="Ngắt", width=60, fg_color="#546e7a",
            hover_color="#37474f", command=self._on_disconnect_selected,
        )
        self.btn_disconnect.pack(side="left", padx=2)

        # Khung hien thi tin nhan
        self.chat_box = ctk.CTkTextbox(right_frame, wrap="word", state="disabled")
        self.chat_box.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)

        # Thanh tien do truyen file (an mac dinh, chi hien khi truyen)
        self.transfer_frame = ctk.CTkFrame(right_frame, height=34)
        self.transfer_frame.grid(row=2, column=0, sticky="ew", padx=10, pady=2)
        self.transfer_frame.grid_columnconfigure(1, weight=1)

        self.transfer_label = ctk.CTkLabel(self.transfer_frame, text="", width=210, anchor="w")
        self.transfer_label.grid(row=0, column=0, padx=(8, 6), pady=4)

        self.transfer_bar = ctk.CTkProgressBar(self.transfer_frame)
        self.transfer_bar.set(0)
        self.transfer_bar.grid(row=0, column=1, sticky="ew", padx=6, pady=4)

        self.btn_cancel_transfer = ctk.CTkButton(
            self.transfer_frame, text="Hủy", width=54, fg_color="#c62828",
            hover_color="#8e0000", command=self._on_cancel_transfer,
        )
        self.btn_cancel_transfer.grid(row=0, column=2, padx=(6, 8), pady=4)
        self.transfer_frame.grid_remove()

        # Thanh nhap tin nhan + gui file
        input_frame = ctk.CTkFrame(right_frame, fg_color="transparent")
        input_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=(4, 10))
        input_frame.grid_columnconfigure(0, weight=1)

        self.msg_entry = ctk.CTkEntry(input_frame, placeholder_text="Nhập tin nhắn...")
        self.msg_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.msg_entry.bind("<Return>", lambda _event: self._on_send_message())

        ctk.CTkButton(
            input_frame, text="Gửi file", width=76, fg_color="#455a64",
            hover_color="#263238", command=self._on_send_file,
        ).grid(row=0, column=1, padx=3)

        ctk.CTkButton(
            input_frame, text="Gửi", width=68, command=self._on_send_message,
        ).grid(row=0, column=2, padx=(3, 0))

        # --- Thanh trang thai duoi cung ---
        self.status_label = ctk.CTkLabel(
            self.app, text="Sẵn sàng", anchor="w", text_color="gray",
            font=ctk.CTkFont(size=12),
        )
        self.status_label.grid(row=2, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 6))

    # ------------------------------------------------------------------
    # Khoi dong / dung
    # ------------------------------------------------------------------

    def start(self):
        """Bat node va cap nhat thong tin dinh danh cuc bo len giao dien."""
        if not self.node.start():
            messagebox.showerror(
                "Lỗi khởi động node",
                f"Không mở được cổng {self.port}.\n"
                "Kiểm tra xem cổng này đã có chương trình khác dùng chưa.",
            )
            self.node.stop()
            return False

        peer_id = self.node.get_local_peer_id()
        fingerprint = self.node.get_local_fingerprint()
        short_id = peer_id[:12] if peer_id else "?"
        short_fp = fingerprint[:20] if fingerprint else "?"
        self.info_label.configure(
            text=f"Tên: {self.username}  |  Cổng: {self.port}  |  ID: {short_id}...  |  FP: {short_fp}..."
        )
        self._set_status(f"Đang lắng nghe trên {self.host}:{self.port}", color="green")
        return True

    def stop(self):
        """Dung node va dong cua so an toan (goi duoc nhieu lan khong loi)."""
        if self._closing:
            return
        self._closing = True
        try:
            self.node.stop()
        except Exception as exc:
            logger.exception("Loi khi dung node: %s", exc)
        try:
            self.app.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 6 callback nhan su kien tu P2PNode
    # ------------------------------------------------------------------

    def on_peer_discovered(self, peer_info):
        """Duoc goi khi tim thay peer moi, ket noi, ngat, doi trust_state hoac offline."""
        peer_id = peer_info.get("peer_id")
        if not peer_id or peer_id == self.node.get_local_peer_id():
            return

        self.peers[peer_id] = dict(peer_info)
        self._render_peer_list()

        if self.selected_peer_id == peer_id:
            self._update_chat_header(self.peers[peer_id])

    def on_message_received(self, peer_id, text, timestamp):
        """Duoc goi khi co tin nhan moi tu peer_id."""
        ts_str = self._format_time(timestamp)
        sender_name = self.peers.get(peer_id, {}).get("name", peer_id[:8])
        line = f"[{ts_str}] {sender_name}: {text}"

        self.messages.setdefault(peer_id, []).append(line)

        if self.selected_peer_id == peer_id:
            self._append_chat_line(line)
        else:
            self.unread_counts[peer_id] = self.unread_counts.get(peer_id, 0) + 1
            self._render_peer_list()

    def on_transfer_progress(self, transfer_id, percent):
        """Duoc goi khi tien do truyen file thay doi (0..100)."""
        self.active_transfer_id = transfer_id
        self.transfer_frame.grid()
        self.transfer_label.configure(text=f"Truyền file {transfer_id[:6]}: {percent}%")
        self.transfer_bar.set(max(0.0, min(1.0, percent / 100.0)))

    def on_transfer_complete(self, transfer_id, filepath, success):
        """Duoc goi khi 1 lan truyen file ket thuc (thanh cong / loi / bi huy)."""
        if self.active_transfer_id == transfer_id:
            self.active_transfer_id = None
            self.transfer_frame.grid_remove()

        if success:
            fname = os.path.basename(filepath) if filepath else transfer_id
            msg = f"[FILE] Hoàn tất: {fname}"
            self._set_status(f"Truyền file xong: {filepath or fname}", color="green")
        else:
            msg = f"[FILE] Thất bại hoặc đã hủy ({transfer_id[:6]})"
            self._set_status(msg, color="orange")

        if self.selected_peer_id:
            self.messages.setdefault(self.selected_peer_id, []).append(msg)
            self._append_chat_line(msg)

    def on_trust_required(self, peer_id, fingerprint, state):
        """Duoc goi khi gap peer NEW hoac MISMATCH."""
        peer_name = self.peers.get(peer_id, {}).get("name", "Không rõ")
        state_str = str(state).upper()

        if "MISMATCH" in state_str:
            title = "Cảnh báo MISMATCH danh tính!"
            body = (
                f"Khóa của {peer_name} ({peer_id[:12]}...) KHÔNG KHỚP với lần trước!\n"
                f"Fingerprint mới: {fingerprint}\n\n"
                "Yes = Vẫn tin cậy (Trust)\n"
                "No = Chặn ngay (Block)\n"
                "Cancel = Để sau"
            )
        else:
            title = "Xác nhận peer mới (NEW)"
            body = (
                f"Phát hiện peer mới: {peer_name} ({peer_id[:12]}...)\n"
                f"Fingerprint: {fingerprint}\n\n"
                "Yes = Tin cậy (Trust)\n"
                "No = Chặn (Block)\n"
                "Cancel = Để sau"
            )

        choice = messagebox.askyesnocancel(title, body, parent=self.app)
        if choice is True:
            self.node.trust_peer(peer_id)
            self._set_status(f"Đã tin cậy {peer_name}", color="green")
        elif choice is False:
            self.node.block_peer(peer_id)
            self._set_status(f"Đã chặn {peer_name}", color="red")

    def on_error(self, message):
        """Duoc goi khi node gap loi (mang, giao thuc, truyen file, ...)."""
        logger.error("[UI ERROR] %s", message)
        self._set_status(f"Lỗi: {message}", color="red")

    # ------------------------------------------------------------------
    # Cac ham xu ly thao tac nguoi dung -> goi xuong P2PNode
    # ------------------------------------------------------------------

    def _on_manual_connect(self):
        ip = self.ip_entry.get().strip()
        port_text = self.port_entry.get().strip()
        if not port_text.isdigit():
            self._set_status("Cổng kết nối phải là số nguyên (1–65535)", color="red")
            return
        ok = self.node.connect(ip, int(port_text))
        if ok:
            self._set_status(f"Đang kết nối tới {ip}:{port_text}...", color="gray")

    def _on_scan_lan(self):
        self.node.discover_peers()
        self._set_status("Đã gửi gói quét LAN", color="gray")

    def _select_peer(self, peer_id):
        self.selected_peer_id = peer_id
        self.unread_counts[peer_id] = 0
        info = self.peers.get(peer_id)
        if info:
            self._update_chat_header(info)

        # Tai lich su SQLite lan dau neu chua co trong bo nho tam
        if peer_id not in self.messages:
            lines = []
            try:
                for row in self.node.get_history(peer_id=peer_id):
                    ts_str = self._format_time(row.get("ts"))
                    sender = "Bạn" if row.get("direction") == "out" else row.get("sender", "Peer")
                    lines.append(f"[{ts_str}] {sender}: {row.get('content', '')}")
            except Exception:
                pass
            self.messages[peer_id] = lines

        self._reload_chat_box(self.messages[peer_id])
        self._render_peer_list()

    def _on_send_message(self):
        peer_id = self.selected_peer_id
        if not peer_id:
            self._set_status("Hãy chọn một peer trước khi gửi tin", color="orange")
            return

        text = self.msg_entry.get().strip()
        if not text:
            return

        if self.node.send_message(peer_id, text):
            ts_str = self._format_time(time.time())
            connected = self.peers.get(peer_id, {}).get("connected", False)
            suffix = "" if connected else " (chờ offline)"
            line = f"[{ts_str}] Bạn: {text}{suffix}"
            self.messages.setdefault(peer_id, []).append(line)
            self._append_chat_line(line)
            self.msg_entry.delete(0, "end")

    def _on_send_file(self):
        peer_id = self.selected_peer_id
        if not peer_id:
            self._set_status("Hãy chọn một peer trước khi gửi file", color="orange")
            return

        filepath = filedialog.askopenfilename(parent=self.app, title="Chọn file để gửi")
        if not filepath:
            return

        transfer_id = self.node.send_file(peer_id, filepath)
        if transfer_id:
            self.active_transfer_id = transfer_id
            fname = os.path.basename(filepath)
            self._set_status(f"Đang đề nghị gửi file: {fname}", color="gray")
            line = f"[FILE] Đang gửi {fname} ({transfer_id[:6]})..."
            self.messages.setdefault(peer_id, []).append(line)
            self._append_chat_line(line)

    def _on_cancel_transfer(self):
        if self.active_transfer_id:
            self.node.cancel_transfer(self.active_transfer_id)

    def _on_trust_selected(self):
        if not self.selected_peer_id:
            return
        if self.node.trust_peer(self.selected_peer_id):
            self._set_status("Đã đánh dấu tin cậy (TRUSTED)", color="green")

    def _on_block_selected(self):
        if not self.selected_peer_id:
            return
        if self.node.block_peer(self.selected_peer_id):
            self._set_status("Đã chặn và ngắt kết nối peer", color="red")

    def _on_disconnect_selected(self):
        if not self.selected_peer_id:
            return
        if self.node.disconnect(self.selected_peer_id):
            self._set_status("Đã ngắt kết nối", color="gray")
        else:
            self._set_status("Peer này hiện chưa kết nối TCP", color="orange")

    # ------------------------------------------------------------------
    # Ham ho tro cap nhat giao dien
    # ------------------------------------------------------------------

    def _render_peer_list(self):
        for widget in self.peer_list_frame.winfo_children():
            widget.destroy()
        self.peer_buttons.clear()

        if not self.peers:
            self.empty_peer_label = ctk.CTkLabel(
                self.peer_list_frame,
                text="Chưa thấy peer nào.\nBấm 'Quét LAN' hoặc nhập IP:Port.",
                text_color="gray",
                justify="center",
            )
            self.empty_peer_label.grid(row=0, column=0, pady=24, padx=8)
            return

        sorted_peers = sorted(
            self.peers.values(),
            key=lambda p: (not p.get("connected", False), p.get("name", "").lower()),
        )
        for row_idx, info in enumerate(sorted_peers):
            pid = info["peer_id"]
            connected = info.get("connected", False)
            status = info.get("status", "online")
            dot = "🟢" if connected else ("🟡" if status == "online" else "⚪")
            unread = self.unread_counts.get(pid, 0)
            badge = f" [{unread}]" if unread > 0 else ""
            label = (
                f"{dot} {info.get('name', 'Unknown')}{badge}\n"
                f"    {info.get('ip', '?')}:{info.get('port', '?')} ({info.get('trust_state', '')})"
            )

            is_selected = pid == self.selected_peer_id
            btn = ctk.CTkButton(
                self.peer_list_frame,
                text=label,
                anchor="w",
                height=48,
                fg_color=("#1f6aa5", "#1f6aa5") if is_selected else ("gray85", "gray22"),
                text_color=("white", "white") if is_selected else ("black", "white"),
                hover_color=("#185685", "#185685") if is_selected else ("gray75", "gray30"),
                command=lambda target_id=pid: self._select_peer(target_id),
            )
            btn.grid(row=row_idx, column=0, sticky="ew", padx=4, pady=3)
            self.peer_buttons[pid] = btn

    def _update_chat_header(self, info):
        conn_text = "Đã kết nối" if info.get("connected") else "Chưa kết nối TCP"
        trust_text = str(info.get("trust_state", ""))
        self.chat_header_label.configure(
            text=f"{info.get('name', 'Unknown')} ({info.get('ip', '?')}:{info.get('port', '?')}) — {conn_text} [{trust_text}]"
        )

    def _reload_chat_box(self, lines):
        self.chat_box.configure(state="normal")
        self.chat_box.delete("1.0", "end")
        if lines:
            self.chat_box.insert("end", "\n".join(lines) + "\n")
        self.chat_box.configure(state="disabled")
        self.chat_box.see("end")

    def _append_chat_line(self, line):
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", line + "\n")
        self.chat_box.configure(state="disabled")
        self.chat_box.see("end")

    def _set_status(self, text, color="gray"):
        self.status_label.configure(text=text, text_color=color)

    @staticmethod
    def _format_time(ts):
        try:
            return datetime.fromtimestamp(float(ts)).strftime("%H:%M:%S")
        except (TypeError, ValueError, OSError):
            return "--:--:--"


def parse_args(argv=None):
    """Ho tro ca tham so vi tri (vd: python main.py 5001 Alice) lan co tuy chon (--port, --name, --host)."""
    parser = argparse.ArgumentParser(description="Chạy node P2P LAN Chat")
    parser.add_argument("pos_port", nargs="?", type=int, help="Cổng TCP lắng nghe (vd 5000, 5001)")
    parser.add_argument("pos_name", nargs="?", type=str, help="Tên hiển thị (vd Alice)")
    parser.add_argument("-p", "--port", type=int, default=None, help="Cổng TCP lắng nghe")
    parser.add_argument("-u", "--name", type=str, default=None, help="Tên hiển thị")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="Địa chỉ bind (mặc định 0.0.0.0)")
    args = parser.parse_args(argv)

    port = args.port if args.port is not None else (args.pos_port if args.pos_port is not None else DEFAULT_LISTEN_PORT)
    if not 1 <= port <= 65535:
        parser.error("Cổng phải nằm trong khoảng 1..65535")

    name = args.name or args.pos_name or f"User-{port}"
    return args.host, port, name.strip() or f"User-{port}"


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] (%(threadName)s) %(message)s",
        datefmt="%H:%M:%S",
    )

    host, port, username = parse_args()

    ctk.set_appearance_mode("System")
    ctk.set_default_color_theme("blue")

    app = ctk.CTk()

    # ==================================================================
    # Khi thanh vien khac code xong ChatController that:
    #   from <thu_muc>.chat_controller import ChatController
    #   controller = ChatController(app, port, username)
    # ==================================================================
    controller = TempChatController(app, port=port, username=username, host=host)

    app.protocol("WM_DELETE_WINDOW", controller.stop)

    if not controller.start():
        try:
            app.destroy()
        except Exception:
            pass
        sys.exit(1)

    try:
        app.mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop()


if __name__ == "__main__":
    main()