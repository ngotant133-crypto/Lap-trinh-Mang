import customtkinter as ctk

from gui.theme import COLORS, FONTS

class ChatBubble(ctk.CTkFrame):
    def __init__(self, master, message):
        super().__init__(master, fg_color="transparent")

        content = message.get("content", "")
        direction = message.get("direction", "received")

        sent = direction == "sent"
        bubble_color = (
            COLORS["sent_bubble"] if sent
            else COLORS["received_bubble"]
        )

        self.grid_columnconfigure(0, weight=1)

        self.bubble_label = ctk.CTkLabel(
            self,
            text=content,
            font=FONTS["message"],
            text_color=COLORS["text"],
            fg_color=bubble_color,
            corner_radius=14,
            wraplength=520,
            justify="left",
            padx=14,
            pady=10,
        )
        self.bubble_label.grid(
            row=0,
            column=0,
            padx=8,
            pady=4,
            sticky="e" if sent else "w",
        )
        self.bind("<Configure>", self._resize_bubble)

    def _resize_bubble(self, event):
        # Keep long messages readable as the chat column changes width.
        self.bubble_label.configure(wraplength=max(180, event.width - 48))
