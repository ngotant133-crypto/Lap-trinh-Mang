import customtkinter as ctk

from gui.chat_bubble import ChatBubble
from gui.theme import COLORS, FONTS


class Chatbox(ctk.CTkFrame):
    def __init__(self, master, ui_state, on_send):
        super().__init__(master, fg_color=COLORS["chat"], corner_radius=0)

        self.ui_state = ui_state
        self.on_send = on_send

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color=COLORS["surface"], corner_radius=0)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        self.title = ctk.CTkLabel(header, text="Chào bạn!", font=FONTS["section"], text_color=COLORS["text"])
        self.title.grid(row=0, column=0, padx=24, pady=(14, 2), sticky="w")

        self.subtitle = ctk.CTkLabel(
            header, 
            text="Chọn một peer để bắt đầu trò chuyện",
            font=FONTS["small"], 
            text_color=COLORS["muted"]
            )
        
        self.subtitle.grid(
            row=1, 
            column=0, 
            padx=24, 
            pady=(0, 12), 
            sticky="w"
            )
        
        self.message_area = ctk.CTkScrollableFrame(
            self, 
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

        composer = ctk.CTkFrame(
            self, 
            fg_color=COLORS["surface"], 
            corner_radius=0
            )
        
        composer.grid(
            row=2, 
            column=0, 
            sticky="ew", 
            padx=14, 
            pady=(0, 14)
            )
        
        composer.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(
            composer, 
            placeholder_text="Nhập tin nhắn...", 
            height=42
            )
        
        self.entry.grid(
            row=0, 
            column=0, 
            sticky="ew", 
            padx=(10, 6), 
            pady=10
            )
        
        self.entry.bind("<Return>", self._submit)

        ctk.CTkButton(
            composer, 
            text="Gửi", 
            width=76, 
            height=42,
            command=self._submit).grid(
                row=0, 
                column=1, 
                padx=(6, 10), 
                pady=10
                )

    def _submit(self, _event=None):
        content = self.entry.get().strip()
        if content and self.ui_state.current_peer_id:
            self.on_send(content)
            self.entry.delete(0, "end")

    def refresh(self):
        peer_id = self.ui_state.current_peer_id
        info = self.ui_state.get_peer(peer_id) if peer_id else None
        name = info.get("name", peer_id) if isinstance(info, dict) else peer_id

        self.title.configure(text=name or "Chào bạn!")
        self.subtitle.configure(text="Đang sẵn sàng trò chuyện" if info else "Chọn một peer để bắt đầu trò chuyện")

        for child in self.message_area.winfo_children():
            child.destroy()

        messages = self.ui_state.get_message(peer_id) if peer_id else ()

        if not messages:
            ctk.CTkLabel(
                self.message_area, 
                text="Cuộc trò chuyện mới bắt đầu từ đây",
                font=FONTS["text"], 
                text_color=COLORS["muted"]).grid(
                    row=0, 
                    column=0, 
                    pady=80
                    )
            
        for row, message in enumerate(messages):
            ChatBubble(
                self.message_area, 
                message).grid(
                    row=row, 
                    column=0, 
                    sticky="ew", 
                    padx=8, pady=3
                    )
