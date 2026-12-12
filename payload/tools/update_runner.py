# -*- coding: utf-8 -*-
"""Lumen Engine sessiz güncelleme yardımcısı. Standart kütüphane dışında bağımlılığı yoktur."""
import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from datetime import datetime


def appdata():
    return os.environ.get("APPDATA") or os.path.expanduser("~")


def log(message):
    try:
        folder = os.path.join(appdata(), "LumenEngine")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "update.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except Exception:
        pass


def wait_for_process(pid):
    if not pid or pid <= 0:
        return
    if os.name == "nt":
        SYNCHRONIZE = 0x00100000
        INFINITE = 0xFFFFFFFF
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(SYNCHRONIZE, False, pid)
        if handle:
            try:
                kernel.WaitForSingleObject(handle, INFINITE)
            finally:
                kernel.CloseHandle(handle)
            return
    while True:
        try:
            os.kill(pid, 0)
            time.sleep(0.5)
        except OSError:
            return
        except Exception:
            return


def safe_members(zf):
    allowed = {"engine", "tools", "assets"}
    names = []
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        if info.is_dir():
            continue
        parts = name.split("/")
        if not name or name.startswith("/") or parts[0] not in allowed or any(x in ("", ".", "..") for x in parts):
            raise RuntimeError("ZIP içindeki dosya yolu güvenli değil: " + name[:120])
        names.append(name)
    if not names or not any(x.startswith("engine/") for x in names):
        raise RuntimeError("ZIP içinde geçerli engine klasörü yok.")
    return names


def run(root, archive, pid, version="0.3"):
    root = os.path.abspath(root)
    if not os.path.isfile(archive) or not os.path.isdir(root):
        raise RuntimeError("Kurulum klasörü veya ZIP bulunamadı.")
    wait_for_process(pid)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = os.path.join(appdata(), "LumenEngine", "update_backups", stamp)
    stage = os.path.join(tempfile.gettempdir(), "LumenEngineStage_" + stamp)
    os.makedirs(backup, exist_ok=True)
    os.makedirs(stage, exist_ok=True)
    replaced = []
    try:
        log("Paket doğrulanıyor")
        with zipfile.ZipFile(archive, "r") as zf:
            safe_members(zf)
            if zf.testzip():
                raise RuntimeError("ZIP dosyası bozuk.")
            zf.extractall(stage)
        for name in ("engine", "tools", "assets"):
            src = os.path.join(stage, name)
            if not os.path.isdir(src):
                continue
            dst = os.path.join(root, name)
            old = os.path.join(backup, name)
            if os.path.isdir(dst):
                shutil.copytree(dst, old, dirs_exist_ok=True)
            replaced.append((name, dst, old))
            shutil.copytree(src, dst, dirs_exist_ok=True)
            log(name + " güncellendi")
        install_json = os.path.join(root, "install.json")
        info = {}
        if os.path.isfile(install_json):
            try:
                with open(install_json, "r", encoding="utf-8-sig") as f:
                    info = json.load(f)
            except Exception:
                info = {}
        info["version"] = version or "0.3"
        info["updated"] = time.time()
        tmp = install_json + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
        os.replace(tmp, install_json)
        log("Güncelleme tamamlandı; uygulama yeniden başlatılıyor")
    except Exception:
        log("HATA: " + traceback.format_exc())
        for name, dst, old in reversed(replaced):
            try:
                if os.path.isdir(dst):
                    shutil.rmtree(dst)
                if os.path.isdir(old):
                    shutil.copytree(old, dst, dirs_exist_ok=True)
            except Exception:
                log("Yedekten geri yükleme başarısız: " + name)
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        try:
            os.remove(archive)
        except OSError:
            pass
    exe = os.path.join(root, "Lumen.exe")
    pythonw = os.path.join(root, "runtime", "venv", "Scripts", "Lumen Engine.exe")
    if not os.path.isfile(pythonw):
        pythonw = os.path.join(root, "runtime", "venv", "Scripts", "pythonw.exe")
    main = os.path.join(root, "engine", "main.py")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if os.path.isfile(exe):
        subprocess.Popen([exe], cwd=root, creationflags=flags, close_fds=True)
    elif os.path.isfile(pythonw) and os.path.isfile(main):
        subprocess.Popen([pythonw, main], cwd=root, creationflags=flags, close_fds=True)
    else:
        log("Uyarı: Otomatik yeniden başlatma için Lumen.exe bulunamadı")
    time.sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--parent-pid", type=int, default=0)
    parser.add_argument("--root", required=True)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--version", default="0.3")
    args = parser.parse_args()
    try:
        run(args.root, args.archive, args.parent_pid, args.version)
    except Exception as ex:
        log("Güncelleme aracı hata verdi: " + str(ex))
        # Yedekten geri dönüldüyse uygulamayı eski haliyle yeniden aç.
        try:
            root = os.path.abspath(args.root)
            exe = os.path.join(root, "Lumen.exe")
            pythonw = os.path.join(root, "runtime", "venv", "Scripts", "Lumen Engine.exe")
            if not os.path.isfile(pythonw):
                pythonw = os.path.join(root, "runtime", "venv", "Scripts", "pythonw.exe")
            main = os.path.join(root, "engine", "main.py")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if os.path.isfile(exe): subprocess.Popen([exe], cwd=root, creationflags=flags)
            elif os.path.isfile(pythonw) and os.path.isfile(main): subprocess.Popen([pythonw, main], cwd=root, creationflags=flags)
        except Exception:
            log("Eski sürüm otomatik başlatılamadı.")
        sys.exit(1)
