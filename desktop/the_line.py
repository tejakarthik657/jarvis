"""Line bar: Line as a thin floating bar in the top-right corner of the screen, over every app and the desktop.
It stays on top while you work, and keeps running in the background when you hide it from the app.

Drag it to move, use the keyboard button to type, or press Ctrl+Space to mute and unmute.
Uses Windows' built-in Edge WebView2 (via pywebview) —
no Electron.

Run:  desktop/.venv/Scripts/python desktop/the_line.py      (backend must be running on :8080)
"""

from __future__ import annotations

import os
import pathlib
import json
import threading
import time
import urllib.request
import webbrowser
from urllib.parse import urlsplit

import webview

DESKTOP_DIR = pathlib.Path(__file__).resolve().parent


def _read_env_token() -> str:
    env_tok = os.getenv("APP_TOKEN", "").strip()
    if env_tok:
        return env_tok
    env_file = DESKTOP_DIR.parent / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if line.startswith("APP_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


BACKEND = os.getenv("LINE_URL", f"http://127.0.0.1:{os.getenv('PORT', '8080')}").rstrip("/")
TOKEN = _read_env_token()
HEADERS = {"X-Equal-Token": TOKEN} if TOKEN else {}
W, PILL_H = 472, 48
H_COLLAPSED, H_MAX = PILL_H, 470
RADIUS = 16                      # sleek Skydive pill corner radius in CSS px; overlay.html uses the same value
RIGHT_GAP, TOP_GAP = 16, 12
HUD_POSITION = os.getenv("HUD_POSITION", "top-center").lower()   # top-center (Skydive style) | top-right


def _shape(win: "webview.Window", sections: list[tuple[int, int]]) -> None:
    """Clip the window to the pill (and the drop-down panel) so nothing but the bar shows on screen."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hwnd = int(win.native.Handle.ToInt64()) if hasattr(win.native, "Handle") else user32.FindWindowW(None, "Jarvis")
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        s = (rect.right - rect.left) / W            # DPI scale (physical px per CSS px)
        w = rect.right - rect.left
        R = int(2 * RADIUS * s)                                            # same corner radius as the page's CSS
        pill = gdi32.CreateRoundRectRgn(0, 0, w + 1, int(PILL_H * s) + 1, R, R)
        for top, bottom in sections:
            panel = gdi32.CreateRoundRectRgn(0, int(top * s), w + 1, int(bottom * s) + 1, R, R)
            gdi32.CombineRgn(pill, pill, panel, 2)  # RGN_OR
            gdi32.DeleteObject(panel)
        if not user32.SetWindowRgn(hwnd, pill, True):
            gdi32.DeleteObject(pill)
    except Exception as e:
        print("shape:", e)


DESKTOP_DIR = pathlib.Path(__file__).resolve().parent


def _keep_on_top(win: "webview.Window") -> None:
    """Re-assert always-on-top. Windows can drop it after a hide/show or when other apps raise themselves, which left
    the bar under the user's windows; this runs every second and costs nothing when the flag is still set."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        try:
            hwnd = int(win.native.Handle.ToInt64())
        except Exception:                                   # not on the UI thread, or another GUI backend
            hwnd = user32.FindWindowW(None, "Jarvis")
        if hwnd and user32.IsWindowVisible(hwnd) and not (user32.GetWindowLongW(hwnd, -20) & 0x8):     # WS_EX_TOPMOST
            user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)    # HWND_TOPMOST, NOSIZE|NOMOVE|NOACTIVATE
    except Exception:
        pass


# Line has two looks, the user's choice (You > Line on desktop, or PUT /api/v1/line {"style": ...}):
#   "bar"   the notification bar in the top-right corner (the default);
#   "round" a small circle in that corner, above every window; click it and it opens into the bar, close the bar and it
#           goes back to the circle. Drag the circle to move it. Both live in this one app.


class LineApi:
    def __init__(self) -> None:
        self.win: webview.Window | None = None
        self.screen_w = 1920
        self.screen_h = 1080
        self.sections: list[tuple[int, int]] = []
        self.visible = True
        self.orb = None                       # the round look: a native glowing circle (orb.py)
        self.style = "bar"
        self.head_shown = False
        self.wake = None                      # optional offline 'Hey Jarvis' wake-word listener (wake_listener.py)

    def set_standby(self, active: bool) -> bool:
        """Tell the offline 'Hey Jarvis' listener whether to listen in standby (True) or yield to Sarvam STT (False)."""
        if self.wake and self.wake.ready:
            self.wake.set_standby(bool(active))
            return True
        return False

    def wake_ready(self) -> bool:
        return bool(self.wake and self.wake.ready)

    def move_by(self, dx: float, dy: float = 0) -> None:
        """Free drag anywhere on screen, kept fully visible."""
        w = self.win
        if not w:
            return
        height = self.sections[-1][1] if self.sections else H_COLLAPSED
        x = max(0, min(int(w.x + dx), self.screen_w - W))
        y = max(0, min(int(w.y + dy), self.screen_h - height))
        w.move(x, y)

    def resize_sections(self, sections: list[list[int]]) -> None:
        measured = [(top, bottom) for top, bottom in sections if PILL_H <= top < bottom <= H_MAX]
        if not self.win or measured == self.sections:
            return
        self.sections = measured
        height = measured[-1][1] if measured else H_COLLAPSED
        if self.win.y + height > self.screen_h:
            self.win.move(self.win.x, max(0, self.screen_h - height))
        self.win.resize(W, height)
        _shape(self.win, measured)

    def open_link(self, url: str) -> bool:
        link = urlsplit(url)
        if link.scheme not in {"http", "https"} or not link.hostname or link.username or link.password:
            return False
        return webbrowser.open(url, new=2)

    def _apply_head(self) -> None:
        """The circle shows only in the round look, and only while the bar is closed."""
        want = self.style == "round" and not self.visible
        if not self.orb or want == self.head_shown:
            return
        self.orb.show(want)
        self.head_shown = want

    def set_style(self, style: str) -> None:
        if style == self.style:
            return
        self.style = style
        if style == "round" and self.visible:          # switching to the circle: fold the bar into it
            self.head_click(show=False)
        self._apply_head()

    def head_click(self, show: bool = True) -> None:
        """Open the bar from the circle (or fold it back), and tell Line so every surface agrees."""
        self._sync_visibility(show)
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/line", data=json.dumps({"visible": show}).encode(), method="PUT",
                                         headers={"content-type": "application/json", **HEADERS})
            urllib.request.urlopen(req, timeout=3).read()
        except OSError:
            pass

    def _sync_visibility(self, visible: bool) -> None:
        if not self.win or self.visible == visible:
            return
        if visible:
            self.win.show()
            _shape(self.win, self.sections)
            self.win.run_js("void window.resumeLine?.()")
        else:
            try:
                self.win.run_js("void window.pauseLine?.()")
            finally:
                self.win.hide()
        self.visible = visible
        self._apply_head()


def _follow_visibility(api: LineApi) -> None:
    while True:
        try:
            request = urllib.request.Request(f"{BACKEND}/api/v1/line/heartbeat", method="POST", headers=HEADERS)
            with urllib.request.urlopen(request, timeout=3) as response:
                body = json.load(response)
            visible = body["visible"]
            for command in body.get("commands") or []:          # the server asks this PC to do something (open a link)
                if command.get("cmd") == "open_url":
                    api.open_link(str(command.get("url") or ""))
            api._sync_visibility(visible)
            api.set_style(body.get("style") or "bar")
            if api.orb and api.head_shown:            # brighter, faster glow while agents work
                with urllib.request.urlopen(urllib.request.Request(f"{BACKEND}/api/v1/agents/load", headers=HEADERS), timeout=3) as r:
                    api.orb.set_working(json.load(r).get("active", 0) > 0)
        except (OSError, ValueError, KeyError):
            pass
        if api.win and api.visible:
            _keep_on_top(api.win)
        time.sleep(1)


def _presence() -> None:
    """Tell Line the laptop is online (queued tasks for it get offered the moment this starts)."""
    import platform
    body = json.dumps({"device": "desktop", "name": platform.node() or "Laptop"}).encode()
    while True:
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/devices/hello", data=body, method="POST",
                                         headers={"content-type": "application/json", **HEADERS})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass
        time.sleep(20)


def _hotkey(api: LineApi) -> None:
    try:
        import keyboard
        def toggle() -> None:
            if api.win and api.visible:
                api.win.run_js("void window.toggleCall?.(true)")
        def toggle_typing() -> None:
            if api.win and api.visible:
                api.win.run_js("void window.toggleTyping?.()")
        last_esc = [0.0]
        def on_esc() -> None:
            now = time.monotonic()
            if now - last_esc[0] <= 0.45:
                last_esc[0] = 0.0
                try:
                    req = urllib.request.Request(f"{BACKEND}/api/v1/tasks/cancel-all", data=b"{}", method="POST",
                                                 headers={"content-type": "application/json", **HEADERS})
                    urllib.request.urlopen(req, timeout=2).read()
                except Exception:
                    pass
                if api.win and api.visible:
                    api.win.run_js("void window.emergencyStop?.()")
            else:
                last_esc[0] = now
        keyboard.add_hotkey("ctrl+space", toggle)
        keyboard.add_hotkey("ctrl+d", toggle_typing)
        keyboard.add_hotkey("esc", on_esc)
    except Exception as e:  # global hotkeys may need extra rights on some systems; the mic button still works
        print("global hotkeys unavailable:", e)


def _single_instance() -> bool:
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel.CreateMutexW(None, False, "Local\\LineTheLine")
    return bool(handle) and ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def _allow_mic_for_line() -> None:
    """Answer WebView2's microphone question for Line's own page.

    pywebview never answers WebView2's PermissionRequested event, and it runs in private mode, so an earlier
    "Allow" is not remembered. WebView2 then shows its permission prompt inside the small shaped bar, where it is
    clipped out of sight, and getUserMedia waits forever: the mic button turns on but nothing is heard
    (seen 15-18 Dec 2026). Only the backend's own origin is allowed, and only the microphone."""
    try:
        from webview.platforms import edgechromium as ec
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState
    except Exception as exc:                      # another GUI backend: nothing to do
        print("mic permission hook unavailable:", exc)
        return
    own = urlsplit(BACKEND)
    original = ec.EdgeChrome.on_webview_ready

    def ready(self, sender, args):
        original(self, sender, args)
        if not args.IsSuccess:
            return

        def on_permission(_sender, e):
            u = urlsplit(str(e.Uri))
            if e.PermissionKind == CoreWebView2PermissionKind.Microphone and (u.scheme, u.netloc) == (own.scheme, own.netloc):
                e.State = CoreWebView2PermissionState.Allow
        sender.CoreWebView2.PermissionRequested += on_permission

    ec.EdgeChrome.on_webview_ready = ready


def main() -> None:
    if not _single_instance():
        return
    api = LineApi()
    try:
        api.screen_w, api.screen_h = webview.screens[0].width, webview.screens[0].height
    except Exception:
        pass
    url = f"{BACKEND}/overlay?v={int(time.time())}" + (f"&token={TOKEN}" if TOKEN else "")      # fresh each start: no stale bar
    start_x = max(0, (api.screen_w - W) // 2) if HUD_POSITION == "top-center" else max(0, api.screen_w - W - RIGHT_GAP)
    win = webview.create_window("Jarvis", url, width=W, height=H_COLLAPSED,
                                x=start_x, y=TOP_GAP, frameless=True,   # top-center Skydive HUD by default
                                on_top=True, transparent=False, background_color="#111216",   # dark-glass Skydive backdrop
                                easy_drag=False, resizable=False, shadow=False, focus=True, min_size=(W, H_COLLAPSED))
    api.win = win
    win.expose(api.move_by, api.resize_sections, api.open_link, api.set_standby, api.wake_ready)
    win.events.shown += lambda: _shape(win, api.sections)
    try:
        from orb import Orb
        api.orb = Orb(lambda: api.head_click(True), diameter=58)
    except Exception as exc:                      # Pillow missing etc.: the bar still works, the round look falls back to it
        print("round look unavailable:", exc)

    def on_local_wake() -> None:
        if api.win and api.visible:
            api.win.run_js("void window.wakeFromLocal?.()")

    def start_wake() -> None:
        try:
            from wake_listener import WakeListener
            wl = WakeListener(on_local_wake)
            if wl.start():
                api.wake = wl
                time.sleep(0.8)
                if api.win:
                    api.win.run_js("void window.setLocalWakeActive?.(true)")
        except Exception as exc:
            print("offline wake init error:", exc)

    def start_highlights() -> None:
        """Phase 4: flash a glowing Skydive ring whenever Jarvis clicks/moves via Windows-MCP."""
        try:
            from highlight_overlay import HighlightOverlay
            ov = HighlightOverlay()
            if not ov.start():
                return
            # Lightweight polling of recent pc_click / pc_move coordinates from backend trace (no extra ws lib!)
            seen_seq = 0
            while True:
                try:
                    req = urllib.request.Request(f"{BACKEND}/api/v1/trace?limit=15", headers=HEADERS)
                    with urllib.request.urlopen(req, timeout=3) as r:
                        data = json.load(r)
                    for ev in data.get("events") or []:
                        seq = int(ev.get("seq") or 0)
                        if seq <= seen_seq:
                            continue
                        seen_seq = seq
                        if ev.get("type") == "mcp.call":
                            d = ev.get("data") or {}
                            tool = str(d.get("tool") or "")
                            args = d.get("args") or {}
                            loc = args.get("loc") or args.get("coordinate")
                            if tool in ("pc_click", "pc_move", "pc_type") and isinstance(loc, list) and len(loc) == 2:
                                lbl = str(args.get("label") or tool.replace("pc_", "").title())
                                ov.flash(int(loc[0]), int(loc[1]), lbl)
                except Exception:
                    pass
                time.sleep(0.45)
        except Exception as exc:
            print("highlight overlay watcher error:", exc)

    def started() -> None:
        _shape(win, api.sections)
        threading.Thread(target=_hotkey, args=(api,), daemon=True).start()
        threading.Thread(target=_presence, daemon=True).start()
        threading.Thread(target=_follow_visibility, args=(api,), daemon=True).start()
        threading.Thread(target=start_wake, daemon=True).start()
        threading.Thread(target=start_highlights, daemon=True).start()

    _allow_mic_for_line()
    webview.start(started, gui="edgechromium")


if __name__ == "__main__":
    main()
