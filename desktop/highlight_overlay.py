"""Phase 4: Skydive-style click-through target highlight overlay for Windows.

Briefly flashes a crisp glowing indigo ring (and optional short label) at (x, y) on the live
desktop whenever Jarvis clicks, moves, or interacts with a native app via Windows-MCP.
Uses built-in tkinter + Win32 click-through flags — zero extra dependencies.
"""
from __future__ import annotations

import queue
import sys
import threading


class HighlightOverlay:
    def __init__(self) -> None:
        self._q: queue.Queue[tuple[int, int, str, int]] = queue.Queue()
        self._started = False

    def start(self) -> bool:
        if sys.platform != "win32" or self._started:
            return False
        self._started = True
        threading.Thread(target=self._run, name="jarvis-highlight", daemon=True).start()
        return True

    def flash(self, x: int, y: int, label: str = "", ms: int = 650) -> None:
        try:
            self._q.put_nowait((int(x), int(y), (label or "")[:36], max(200, min(int(ms), 2500))))
        except Exception:
            pass

    def _run(self) -> None:
        try:
            import ctypes
            import tkinter as tk
        except Exception as exc:
            print("highlight overlay unavailable:", exc)
            return

        root = tk.Tk()
        root.withdraw()
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOPMOST = 0x00000008
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000

        def show_ring(x: int, y: int, label: str, ms: int) -> None:
            size = 96
            pad = 120 if label else 0
            w, h = size + pad, size + (28 if label else 0)
            left, top = max(0, x - size // 2 - pad // 2), max(0, y - size // 2)
            win = tk.Toplevel(root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            bg = "#010203"
            win.configure(bg=bg)
            win.attributes("-transparentcolor", bg)
            win.geometry(f"{w}x{h}+{left}+{top}")
            cv = tk.Canvas(win, width=w, height=h, bg=bg, highlightthickness=0)
            cv.pack()
            cx, cy = w // 2, size // 2
            # Outer soft glow + crisp Skydive indigo ring + center dot
            cv.create_oval(cx - 28, cy - 28, cx + 28, cy + 28, outline="#6366f1", width=2)
            cv.create_oval(cx - 18, cy - 18, cx + 18, cy + 18, outline="#a5b4fc", width=3)
            cv.create_oval(cx - 4, cy - 4, cx + 4, cy + 4, fill="#38bdf8", outline="")
            if label:
                cv.create_rectangle(cx - 72, cy + 32, cx + 72, cy + 54, fill="#111216", outline="#6366f1", width=1)
                cv.create_text(cx, cy + 43, text=label, fill="#f5f6fa", font=("Segoe UI", 8, "bold"))
            win.update_idletasks()
            try:
                hwnd = int(win.frame(), 16)
                style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
            except Exception:
                pass
            win.after(ms, win.destroy)

        def pump() -> None:
            try:
                while True:
                    x, y, label, ms = self._q.get_nowait()
                    show_ring(x, y, label, ms)
            except queue.Empty:
                pass
            root.after(40, pump)

        root.after(40, pump)
        root.mainloop()
