import customtkinter as ctk

from gui.theme import COLORS, FONTS
from gui.trust_dialog import TrustDialog
from gui.transfer_panel import TransferPanel


class PeerDetails(ctk.CTkFrame):
    def __init__(self, master, ui_state):
        super().__init__(master, fg_color=COLORS["sidebar"], corner_radius=0)

        self.ui_state = ui_state
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self, 
            text="Hồ sơ peer", 
            font=FONTS["section"],
            text_color=COLORS["text"]).grid(row=0, column=0, padx=20, pady=(24, 20), sticky="w")
        
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=1, column=0, sticky="new", padx=16)
        self.transfer_panel = TransferPanel(self.content, ui_state)

    def refresh(self):
        for child in self.content.winfo_children():
            if child != self.transfer_panel:
                child.destroy()

        peer_id = self.ui_state.current_peer_id
        info = self.ui_state.get_peer(peer_id) if peer_id else None

        if not info:
            ctk.CTkLabel(
                self.content, 
                text="Chọn một cuộc trò chuyện để xem thông tin peer.",
                font=FONTS["text"], text_color=COLORS["muted"], 
                wraplength=220,
                justify="left").pack(anchor="w", padx=4, pady=8)
            return
        
        name = info.get("name", peer_id) if isinstance(info, dict) else str(peer_id)

        ctk.CTkLabel(
            self.content, 
            text=str(name)[:1].upper(), 
            width=68, 
            height=68,
            corner_radius=34,
            fg_color=COLORS["accent"], 
            text_color=COLORS["accent_text"],
            font=FONTS["avatar"]).pack(anchor="center", pady=(8, 12))
        
        ctk.CTkLabel(
            self.content, 
            text=name, 
            font=FONTS["section"], 
            text_color=COLORS["text"]).pack(pady=(0, 12))
        
        fields = [("PEER ID", peer_id), ("ĐỊA CHỈ", info.get("ip", "Chưa có") if isinstance(info, dict) else "Chưa có"),
                  ("TIN CẬY", self.ui_state.get_trust_status(peer_id))]
        
        for label, value in fields:
            ctk.CTkLabel(
                self.content, 
                text=label, 
                font=FONTS["eyebrow"],
                text_color=COLORS["muted"]).pack(anchor="w", pady=(10, 3))
            
            status = str(value).upper()
            color = COLORS["danger"] if status in {"MISMATCH", "BLOCKED"} else COLORS["success"] if status in {"TRUSTED", "VERIFIED"} else COLORS["text"]
            
            ctk.CTkLabel(
                self.content, 
                text=str(value), 
                font=FONTS["text"], 
                text_color=color,
                wraplength=220, justify="left").pack(anchor="w")
        
        ctk.CTkButton(
            self.content, 
            text="Xem chi tiết trust", 
            height=34,
            command=lambda: TrustDialog(self.winfo_toplevel(), 
                                        peer_id,
                                        self.ui_state.get_trust_status(peer_id))).pack(
                                            anchor="w", 
                                            fill="x", 
                                            pady=(14, 4)
                                            )
        
        self.transfer_panel.pack(fill="x", pady=(12, 0))
