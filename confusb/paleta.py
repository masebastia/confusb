# SPDX-License-Identifier: GPL-3.0-or-later
"""Los colores de confusb (tema oscuro y tema claro). Sin GTK: los usan la ventana (ajustes.py, fondo.py) y la
interfaz web (web.py), para que las dos se vean igual."""
import os

RES = os.path.join(os.path.dirname(__file__), "recursos")

OSCURO = {
    "bg": "#0a1120", "bg2": "#10203a", "panel": "#111c2e", "panel_hover": "#16243a", "border": "#1f3049",
    "text": "#e6edf3", "dim": "#8b9bb0", "ok": "#3fb950", "warn": "#e3b341", "danger": "#f85149",
    "brand": "#3fb950", "card": (17, 28, 46), "card_hover": (22, 36, 58), "glass": (20, 34, 56),
    "glass_alpha": 0.47, "glass_border": "rgba(255, 255, 255, 0.18)", "glass_input": "rgba(8, 16, 30, 0.59)",
    "icono": "transparent",
}
CLARO = {
    "bg": "#f6f8fa", "bg2": "#e8f0fb", "panel": "#ffffff", "panel_hover": "#f3f8ff", "border": "#d0d7de",
    "text": "#1f2328", "dim": "#656d76", "ok": "#1a7f37", "warn": "#9a6700", "danger": "#cf222e",
    "brand": "#1a7f37", "card": (255, 255, 255), "card_hover": (243, 248, 255), "glass": (255, 255, 255),
    "glass_alpha": 0.45, "glass_border": "rgba(255, 255, 255, 0.86)", "glass_input": "rgba(255, 255, 255, 0.67)",
    "icono": "#3d4b61",
}
