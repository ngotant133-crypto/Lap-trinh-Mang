# mỗi tuplecos thứ tự(light mode, dark mode, system mode)
COLORS = {
    #background
    "window": ("#f3f6fb", "#15101f"),
    "header": ("#ffffff", "#151d2b"),
    "sidebar": ("#f7f9fc", "#182231"),
    "chat": ("#eef2f7", "#10151f"),

    #panel
    "surface": ("#ffffff", "#1b2736"),
    "surface_alt": ("#e9eef5", "#263447"),
    "border": ("#d7dfea", "#334155"),

    #text
    "text": ("#182230", "#f3f6fc"),
    "muted": ("#667085", "#a6b0c0"),

    #primary
    "primary": ("#2563eb", "#3b82f6"),
    "primary_hover": ("#1d4ed8", "#2563eb"),

    #messenger
    "sent_bubble": ("#dbeafe", "#1d4ed8"),
    "received_bubble": ("#ffffff", "#263447"),

    #status
    "success": ("#15803d", "#22c55e"),
    "warning": ("#b45309", "#f59e0b"),
    "danger": ("#b91c1c", "#f87171"),
}

# font sử dụng trong giao diện
FONTS = {
    "app_title": ("Segoe UI", 17, "bold"),
    "section": ("Segoe UI", 13, "bold"),
    "text": ("Segoe UI", 11),
    "messenger": ("Segoe UI", 11),
    "small": ("Segoe UI", 9),
}

# kích thước cửa sổ và các cột
WINDOW = {
    "title": "P2P Chat",
    "width": 1280,
    "height": 800,
    "min_width": 980,
    "min_height": 620,
    "sidebar_width": 250,
    "details_width": 260,
}

# chế độ giao diện mặc dịnh
DEFAULT_APPEARANCE_MODE = "Dark"

# màu mặc định của customtkinter
DEFAULT_COLOR_THEME = "white"
