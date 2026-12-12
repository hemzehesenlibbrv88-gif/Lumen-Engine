# -*- coding: utf-8 -*-
import os, sys, traceback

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


def main():
    import webview
    from backend import Api
    api = Api(ENGINE_DIR)
    webview.create_window("Lumen Engine", os.path.join(ENGINE_DIR, "ui", "index.html"), js_api=api,
                          width=1440, height=900, min_size=(1100, 700), background_color="#10131b")
    webview.start()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        fatal(traceback.format_exc())
