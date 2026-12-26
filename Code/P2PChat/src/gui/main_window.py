import customtkinter as ctk

from gui.theme import (
    COLORS, 
    FONTS, 
    WINDOW, 
    DEFAULT_APPEARANCE_MODE
)

from gui.ui_state import UIState


class MainWindow(ctk.CTkFrame):
    """Three pane peer messenger shell, backed by the shared UIState."""

    def __init__(self, master, ui_state: UIState, controller=None):
        super().__init__(
            master, 
            fg_color=COLORS["window"], 
            corner_radius=0
        )

        # dùng chung UIState
        self.ui_state = ui_state

        # tích hợp controller
        self.controller = controller

        # thiết lập bố cục
        self.peer_buttons = {}

        # xây dựng giao diện
        self._configure_layout()
        self._create_header()
        self._create_content()

        # hiển thị trạng thái ban đầu
        self._create_statusbar()
        self.refresh_peers()
        self.refresh_statusbar()

    # LAYOUT
    def _configure_layout(self):
        # cột: sidebar - chatbox - peer dentails
        self.grid_columnconfigure(
            0, 
            weight=0, 
            minsize=WINDOW["sidebar_width"]
        )

        self.grid_columnconfigure(
            1, 
            weight=1, 
            minsize=420
        )

        self.grid_columnconfigure(
            2, 
            weight=0, 
            minsize=WINDOW["details_width"]
        )

        # hàng: header - content - statusbar
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)

    # HEADER
    def _create_header(self):
        self.header = ctk.CTkFrame(
            self, 
            fg_color=COLORS["header"], 
            corner_radius=0, height=68
        )

        self.header.grid(
            row=0, 
            column=0, 
            columnspan=3, 
            sticky="ew"
        )

        self.header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.header, 
            text="✦  P2P MESSENGER", 
            font=FONTS["app_title"],
            text_color=COLORS["text"]).grid(row=0, column=0, padx=24, pady=16, sticky="w")

        # chuyển đổi light / dark
        self.theme_selector = ctk.CTkSegmentedButton(
            self.header, 
            values=["Light", "Dark"], 
            command=self._change_theme,
            fg_color=COLORS["surface_alt"], 
            selected_color=COLORS["primary"],
            selected_hover_color=COLORS["primary_hover"], 
            text_color=COLORS["text"]
        )

        self.theme_selector.grid(
            row=0, 
            column=1, 
            padx=22, 
            pady=12
        )

        self.theme_selector.set(DEFAULT_APPEARANCE_MODE)

    # CONTENT
    def _create_content(self):
        # sidebar
        self.sidebar_host = ctk.CTkFrame(
            self, 
            fg_color=COLORS["sidebar"], 
            corner_radius=0
        )

        self.sidebar_host.grid(
            row=1, 
            column=0, 
            sticky="nsew"
        )

        self.sidebar_host.grid_rowconfigure(2, weight=1)

        self.sidebar_host.grid_columnconfigure(0, weight=1)

        # chatbox
        self.chatbox_host = ctk.CTkFrame(
            self, 
            fg_color=COLORS["chat"], 
            corner_radius=0
        )

        self.chatbox_host.grid(
            row=1, 
            column=1, 
            sticky="nsew"
        )

        self.chatbox_host.grid_rowconfigure(1, weight=1)

        self.chatbox_host.grid_columnconfigure(0, weight=1)

        # peer details
        self.peer_details_host = ctk.CTkFrame(
            self, 
            fg_color=COLORS["sidebar"], 
            corner_radius=0
        )

        self.peer_details_host.grid(row=1, column=2, sticky="nsew")

        self.peer_details_host.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self.sidebar_host, 
            text="Bạn bè quanh đây", 
            font=FONTS["section"],
            text_color=COLORS["text"]).grid(
                row=0, 
                column=0, 
                padx=20, 
                pady=(24, 4), 
                sticky="w"
                )
        
        ctk.CTkLabel(
            self.sidebar_host, 
            text="PEER ĐANG KẾT NỐI", 
            font=FONTS["eyebrow"],
            text_color=COLORS["primary"]).grid(
                row=1, 
                column=0, 
                padx=20, 
                pady=(16, 8), 
                sticky="w"
                )
        
        self.peer_list = ctk.CTkScrollableFrame(
            self.sidebar_host, 
            fg_color="transparent",
            scrollbar_button_color=COLORS["border"]
        )

        self.peer_list.grid(
            row=2, 
            column=0, 
            sticky="nsew", 
            padx=10, 
            pady=(0, 12)
        )

        self.peer_list.grid_columnconfigure(0, weight=1)

        self.chat_header = ctk.CTkFrame(
            self.chatbox_host, 
            fg_color=COLORS["surface"], 
            corner_radius=0, 
            height=76
        )

        self.chat_header.grid(
            row=0, 
            column=0, 
            sticky="ew"
        )

        self.chat_header.grid_columnconfigure(0, weight=1)

        self.chat_title = ctk.CTkLabel(
            self.chat_header, 
            text="Chào bạn! 👋", 
            font=FONTS["section"], 
            text_color=COLORS["text"]
        )

        self.chat_title.grid(
            row=0, 
            column=0, 
            padx=24, 
            pady=(14, 2), 
            sticky="w"
        )

        self.chat_subtitle = ctk.CTkLabel(
            self.chat_header, 
            text="Chọn một peer để bắt đầu trò chuyện",
            font=FONTS["small"], 
            text_color=COLORS["muted"]
        )

        self.chat_subtitle.grid(
            row=1, 
            column=0, 
            padx=24, 
            pady=(0, 12), 
            sticky="w"
        )

        self.message_area = ctk.CTkScrollableFrame(
            self.chatbox_host, 
            fg_color="transparent"
        )

        self.message_area.grid(
            row=1, 
            column=0, 
            sticky="nsew", 
            padx=16, 
            pady=14
        )

        self.message_area.grid_columnconfigure(0, weight=1)

        self.empty_chat = ctk.CTkLabel(
            self.message_area, 
            text="✨\n\nCuộc trò chuyện mới bắt đầu từ đây",
            font=FONTS["text"], 
            text_color=COLORS["muted"], 
            justify="center"
        )

        self.empty_chat.grid(
            row=0, 
            column=0, 
            sticky="nsew", 
            pady=80
        )

        ctk.CTkLabel(
            self.peer_details_host, 
            text="Hồ sơ peer", 
            font=FONTS["section"],
            text_color=COLORS["text"]).grid(
                row=0, 
                column=0, 
                padx=20, 
                pady=(24, 20), 
                sticky="w"
                )
        
        self.details_content = ctk.CTkFrame(
            self.peer_details_host, 
            fg_color="transparent"
        )

        self.details_content.grid(
            row=1, 
            column=0, 
            sticky="new", 
            padx=16
        )

        self._show_peer_details(None)

    def refresh_peers(self):
        for child in self.peer_list.winfo_children():
            child.destroy()

        self.peer_buttons.clear()

        peers = self.ui_state.get_peers()
        if not peers:
            ctk.CTkLabel(
                self.peer_list, 
                text="Chưa tìm thấy peer nào.\nCác peer sẽ xuất hiện tại đây.",
                font=FONTS["text"], 
                text_color=COLORS["muted"], 
                justify="left",
                wraplength=210).grid(
                    row=0, 
                    column=0, 
                    padx=10, 
                    pady=14, 
                    sticky="w"
                    )
            
            self._show_peer_details(None)
            return
        for row, (peer_id, info) in enumerate(peers.items()):
            name = self._peer_name(peer_id, info)
            button = ctk.CTkButton(
                self.peer_list, 
                text=f"●   {name}\n      {peer_id}", 
                anchor="w", 
                height=60,
                font=FONTS["text"], 
                fg_color=COLORS["peer_selected"] if peer_id == self.ui_state.current_peer_id else "transparent",
                hover_color=COLORS["surface_alt"], 
                text_color=COLORS["text"], 
                corner_radius=12,
                command=lambda selected=peer_id: self.select_peer(selected)
            )

            button.grid(
                row=row, 
                column=0, 
                sticky="ew", 
                padx=4, 
                pady=3
            )

            self.peer_buttons[peer_id] = button
        self.refresh_chat()

    def select_peer(self, peer_id):
        self.ui_state.set_current_peer(peer_id)
        self.refresh_peers()

    def refresh_chat(self):
        peer_id = self.ui_state.current_peer_id
        info = self.ui_state.get_peer(peer_id) if peer_id else None
        self.chat_title.configure(text=self._peer_name(peer_id, info) if info else "Chào bạn! 👋")
        self.chat_subtitle.configure(text="Đang sẵn sàng trò chuyện" if info else "Chọn một peer để bắt đầu trò chuyện")
        for child in self.message_area.winfo_children():
            child.destroy()

        messages = self.ui_state.get_massage(peer_id) if peer_id else ()
        if not messages:
            ctk.CTkLabel(
                self.message_area, 
                text="✨\n\nCuộc trò chuyện mới bắt đầu từ đây",
                font=FONTS["text"], 
                text_color=COLORS["muted"], 
                justify="center").grid(
                    row=0, 
                    column=0, 
                    pady=80
                    )
            
        for row, message in enumerate(messages):
            content = message.get("content", str(message)) if isinstance(message, dict) else str(message)
            
            ctk.CTkLabel(
                self.message_area, 
                text=content, font=FONTS["text"], 
                text_color=COLORS["text"],
                fg_color=COLORS["received_bubble"], 
                corner_radius=14, wraplength=520,
                padx=14, pady=10).grid(
                    row=row, 
                    column=0, 
                    padx=8, 
                    pady=5, 
                    sticky="w"
                    )
            
        self._show_peer_details(info, peer_id)

    def _show_peer_details(self, info, peer_id=None):
        for child in self.details_content.winfo_children():
            child.destroy()

        if not info:
            ctk.CTkLabel(
                self.details_content, 
                text="Chọn một cuộc trò chuyện\nđể xem thông tin peer.",
                font=FONTS["text"], 
                text_color=COLORS["muted"], 
                justify="left",
                wraplength=220).pack(
                    anchor="w", 
                    padx=4, 
                    pady=8
                    )
            return
        
        name = self._peer_name(peer_id, info)
        
        ctk.CTkLabel(
            self.details_content, 
            text=name[:1].upper(), 
            width=68, 
            height=68,
            corner_radius=34, 
            fg_color=COLORS["accent"], 
            text_color=COLORS["accent_text"],
            font=FONTS["avatar"]).pack(anchor="center", pady=(8, 12))
        
        ctk.CTkLabel(
            self.details_content, 
            text=name, 
            font=FONTS["section"], 
            text_color=COLORS["text"]).pack(pady=(0, 4))
        
        ctk.CTkLabel(
            self.details_content, 
            text="●  Đang hoạt động", 
            font=FONTS["small"],
            text_color=COLORS["success"]).pack(pady=(0, 18))
        
        fields = [("PEER ID", peer_id), 
                  ("ĐỊA CHỈ", info.get("ip", "Chưa có") if isinstance(info, dict) else "Chưa có"),
                  ("TIN CẬY", self.ui_state.get_trust_status(peer_id).title())]
        
        for label, value in fields:
            ctk.CTkLabel(
                self.details_content, 
                text=label, 
                font=FONTS["eyebrow"], 
                text_color=COLORS["muted"]).pack(anchor="w", pady=(10, 3))
            
            ctk.CTkLabel(
                self.details_content, 
                text=str(value), 
                font=FONTS["text"], 
                text_color=COLORS["text"],
                wraplength=220, justify="left").pack(anchor="w")

    @staticmethod
    def _peer_name(peer_id, info):
        return str(info.get("name", peer_id) if isinstance(info, dict) else peer_id)

    def _create_statusbar(self):
        self.statusbar_host = ctk.CTkFrame(
            self, fg_color=COLORS["header"], 
            corner_radius=0, 
            height=36
        )

        self.statusbar_host.grid(
            row=2, 
            column=0, 
            columnspan=3, 
            sticky="ew"
        )

        self.statusbar_host.grid_columnconfigure(0, weight=1)

        self.status_label = ctk.CTkLabel(
            self.statusbar_host, 
            text="", 
            font=FONTS["small"], 
            text_color=COLORS["muted"]
        )

        self.status_label.grid(
            row=0, 
            column=0, 
            padx=18, 
            pady=8, 
            sticky="w"
        )

        ctk.CTkLabel(
            self.statusbar_host, 
            text="Kết nối ngang hàng · P2P", 
            font=FONTS["small"],
            text_color=COLORS["muted"]).grid(row=0, column=1, padx=18, pady=8, sticky="e")

    # theme
    def _change_theme(self, mode):
        ctk.set_appearance_mode(mode.lower())

    # refresh UI
    def refresh_statusbar(self):
        status = self.ui_state.connection_status.replace("_", " ").title()
        self.status_label.configure(text=f"●  Kết nối: {status}")
