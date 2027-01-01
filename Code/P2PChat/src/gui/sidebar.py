import customtkinter as ctk

from gui.theme import COLORS, FONTS


class Sidebar(ctk.CTkFrame):
    def __init__(self, master, ui_state, on_peer_selected):
        super().__init__(master, fg_color=COLORS["sidebar"], corner_radius=0)
        
        self.ui_state = ui_state
        self.on_peer_selected = on_peer_selected

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(
            self, 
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
            self, 
            text="PEER ĐANG KẾT NỐI", 
            font=FONTS["eyebrow"],
            text_color=COLORS["primary"]).grid(
                row=1, 
                column=0, 
                padx=20, 
                pady=(16, 8), 
                sticky="w"
                )
        
        self.peer_list = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=COLORS["border"])
        self.peer_list.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 12))
        self.peer_list.grid_columnconfigure(0, weight=1)
        self.refresh()

    def refresh(self):
        for child in self.peer_list.winfo_children():
            child.destroy()

        peers = self.ui_state.get_peers()

        if not peers:
            ctk.CTkLabel(
                self.peer_list, 
                text="Chưa tìm thấy peer nào.\nCác peer sẽ xuất hiện tại đây.",
                font=FONTS["text"], 
                text_color=COLORS["muted"], 
                wraplength=210,
                justify="left").grid(row=0, column=0, padx=10, pady=14, sticky="w")
            return
        
        for row, (peer_id, info) in enumerate(peers.items()):
            name = info.get("name", peer_id) if isinstance(info, dict) else peer_id
            selected = peer_id == self.ui_state.current_peer_id

            ctk.CTkButton(
                self.peer_list, 
                text=f"●  {name}\n    {peer_id}", 
                anchor="w", 
                height=60,
                font=FONTS["text"], 
                fg_color=COLORS["peer_selected"] if selected else "transparent", 
                hover_color=COLORS["surface_alt"], 
                text_color=COLORS["text"], 
                corner_radius=12,
                command=lambda value=peer_id: self.on_peer_selected(value)).grid(
                              row=row, 
                              column=0, 
                              sticky="ew", 
                              padx=4, 
                              pady=3
                              )
