"""Optional Windows pilot window: private QR and read-only radio/model status."""
import argparse
import ipaddress
import json
import os
import re
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk
from urllib.request import ProxyHandler, build_opener

import qrcode
from PIL import ImageTk

MODELS = {"tiny": "Tiny", "base": "Base", "small": "Small",
          "medium": "Medium", "large-v3": "Large v3"}


def links(host, address, port, key):
    ip = ipaddress.IPv4Address(address)
    if not ip.is_private or ip.is_unspecified or not re.fullmatch(r"[a-z0-9-]{1,63}\.local", host):
        raise ValueError("expected a private IPv4 address and .local hostname")
    if not 1 <= port <= 65535 or not re.fullmatch(r"[A-Fa-f0-9]{32}", key):
        raise ValueError("expected a valid radio port and a 32-digit hexadecimal key")
    base = f"http://{host}:{port}"
    return base, f"{base}/?key={key}", f"http://{ip}:{port}/model?key={key}"


def state(endpoint):
    try:
        with build_opener(ProxyHandler({})).open(endpoint, timeout=1.5) as response:
            data = json.loads(response.read(2048))
        phase, model = data.get("state"), MODELS.get(data.get("model"), "")
        if phase == "ready" and model:
            return "Radio activa", "#9cf1bf", f"Whisper {model} cargado"
        if phase == "error":
            return "Radio: motor con error", "#ffafae", f"No se pudo cargar Whisper {model}"
        if phase == "loading":
            return "Radio en línea", "#fce08a", f"Cargando Whisper {model}…"
        return "Radio iniciando", "#fce08a", "Whisper iniciando…"
    except (OSError, ValueError, AttributeError, TypeError):
        return "Radio inactiva", "#ffafae", "Estado del modelo no disponible"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="obs-lan-interpreter.local")
    parser.add_argument("--address", required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    base, share, endpoint = links(args.host, args.address, args.port, os.environ["OBS_LAN_PILOT_KEY"])
    root = tk.Tk()
    root.title("OBS LAN Interpreter · Panel de radio")
    root.configure(bg="#151934", padx=18, pady=14)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    style = ttk.Style(root)
    style.configure("Panel.TCheckbutton", background="#151934", foreground="#f7f8ff")
    pool = ThreadPoolExecutor(max_workers=1)
    def row(text, size=11, fg="#f7f8ff"):
        label = tk.Label(root, text=text, bg="#151934", fg=fg, font=("Segoe UI", size), justify="left")
        label.pack(fill="x", pady=2)
        return label
    row("Panel de radio local", 18)
    radio = row("Comprobando radio…", 13)
    model = row("Comprobando Whisper…", 12)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=4)
    qr.add_data(share)
    qr.make(fit=True)
    image = ImageTk.PhotoImage(qr.make_image(fill_color="black", back_color="white").convert("RGB"))
    tk.Label(root, image=image, bg="#151934", padx=0, pady=0).pack(pady=12)
    row(base, 11)
    row("Escanea el QR desde la misma red Wi-Fi.", 10, "#cbd1ed")
    row("El QR y el enlace copiado dan acceso a la escucha.", 9, "#cbd1ed")
    feedback = row("", 9)
    def copy_link():
        root.clipboard_clear()
        root.clipboard_append(share)
        feedback.config(text="Enlace de escucha copiado.")
    ttk.Button(root, text="Copiar enlace de escucha", command=copy_link).pack(fill="x", pady=(4, 6))
    pinned = tk.BooleanVar(value=True)
    ttk.Checkbutton(root,text="Siempre encima",variable=pinned,style="Panel.TCheckbutton",
                    command=lambda:root.attributes("-topmost",pinned.get())).pack(anchor="w")
    def refresh():
        job = pool.submit(state, endpoint)
        def show():
            if not job.done():
                root.after(100, show)
                return
            title, color, info = job.result()
            radio.config(text=title, fg=color)
            model.config(text=info)
            root.after(1000, refresh)
        show()
    root.after(0, refresh)
    try:
        root.mainloop()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
