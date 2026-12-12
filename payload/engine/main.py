# -*- coding: utf-8 -*-
import ctypes
import os
import sys
import threading
import time
import traceback

ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ENGINE_DIR)


def fatal(msg):
    try:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        os.makedirs(os.path.join(base, "LumenEngine"), exist_ok=True)
        with open(os.path.join(base, "LumenEngine", "error.log"), "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, msg[-900:], "Lumen Engine - Hata", 0x10)
    except Exception:
        print(msg)


def set_windows_branding():
    if sys.platform != "win32":
        return

    try:
        from ctypes import wintypes

        app_id = ctypes.WinDLL("shell32", use_last_error=True).SetCurrentProcessExplicitAppUserModelID
        app_id.argtypes = [wintypes.LPCWSTR]
        app_id.restype = ctypes.c_long
        result = app_id("LumenEngine.Desktop")
        if result != 0:
            raise OSError("Windows uygulama kimliği ayarlanamadı: %s" % result)

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        find_window = user32.FindWindowW
        find_window.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        find_window.restype = wintypes.HWND
        load_image = user32.LoadImageW
        load_image.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        load_image.restype = wintypes.HANDLE
        send_message = user32.SendMessageW
        send_message.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
        ]
        send_message.restype = wintypes.LPARAM

        icon_path = os.path.abspath(os.path.join(ENGINE_DIR, "..", "assets", "logo.ico"))
        icon = load_image(None, icon_path, 1, 0, 0, 0x0010 | 0x0040)
        if not icon:
            raise ctypes.WinError(ctypes.get_last_error())

        def apply_window_icon():
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                hwnd = find_window(None, "Lumen Engine")
                if hwnd:
                    send_message(hwnd, 0x0080, 0, icon)
                    send_message(hwnd, 0x0080, 1, icon)
                    return
                time.sleep(0.1)

        threading.Thread(target=apply_window_icon, daemon=True, name="LumenWindowBranding").start()
    except Exception:
        fatal(traceback.format_exc())


def main():
    import webview
    from backend import Api
    set_windows_branding()
    api = Api(ENGINE_DIR)
    webview.create_window("Lumen Engine", os.path.join(ENGINE_DIR, "ui", "index.html"), js_api=api,
                          width=1440, height=900, min_size=(1100, 700), background_color="#10131b")
    webview.start()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        fatal(traceback.format_exc())
