# -*- coding: utf-8 -*-
"""İlk 0.2 -> 0.3 yükseltme yardımcısı; sonraki güncellemeler uygulama içinden yapılır."""
import os, sys, json, shutil, subprocess, tempfile, time, traceback
from datetime import datetime

SOURCE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(SOURCE, "payload")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(message):
    path = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "LumenEngine", "update-bootstrap.log")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))


def stop_old_app(root):
    ps = r'''
$root = $args[0]
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | ForEach-Object {
  $p = $_
  if (($p.Name -eq 'Lumen.exe') -and $p.ExecutablePath -and $p.ExecutablePath.StartsWith($root,[StringComparison]::OrdinalIgnoreCase)) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
  }
  elseif (($p.Name -eq 'pythonw.exe' -or $p.Name -eq 'python.exe') -and $p.CommandLine -and $p.CommandLine.Contains((Join-Path $root 'engine\main.py'))) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
  }
}
'''
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps, root],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN, timeout=25)
    time.sleep(2)


def run(root):
    root = os.path.abspath(root)
    if not os.path.isfile(os.path.join(root, "install.json")):
        raise RuntimeError("Kurulum klasörü install.json içermiyor.")
    if not os.path.isdir(PAYLOAD):
        raise RuntimeError("Güncelleme payload klasörü bulunamadı.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "LumenEngine", "update_backups", "bootstrap_" + stamp)
    os.makedirs(backup, exist_ok=True)
    log("Eski sürüm kapatılıyor")
    stop_old_app(root)
    replaced = []
    try:
        for name in ("engine", "tools", "assets"):
            src = os.path.join(PAYLOAD, name)
            if not os.path.isdir(src): continue
            dst = os.path.join(root, name)
            old = os.path.join(backup, name)
            if os.path.isdir(dst): shutil.copytree(dst, old, dirs_exist_ok=True)
            replaced.append((dst, old))
            shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            log(name + " güncellendi")
        with open(os.path.join(root, "install.json"), "r", encoding="utf-8-sig") as f:
            info = json.load(f)
        info["version"] = "0.3"; info["updated"] = time.time()
        tmp = os.path.join(root, "install.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f: json.dump(info, f, ensure_ascii=False, indent=2)
        os.replace(tmp, os.path.join(root, "install.json"))
    except Exception:
        log("HATA: " + traceback.format_exc())
        for dst, old in reversed(replaced):
            try:
                if os.path.isdir(dst): shutil.rmtree(dst)
                if os.path.isdir(old): shutil.copytree(old, dst, dirs_exist_ok=True)
            except Exception: log("Geri yükleme hatası: " + dst)
        raise
    log("0.3 yükseltmesi tamamlandı; başlatılıyor")
    exe = os.path.join(root, "Lumen.exe")
    pyw = os.path.join(root, "runtime", "venv", "Scripts", "pythonw.exe")
    main = os.path.join(root, "engine", "main.py")
    if os.path.isfile(exe): subprocess.Popen([exe], cwd=root, creationflags=NOWIN)
    elif os.path.isfile(pyw): subprocess.Popen([pyw, main], cwd=root, creationflags=NOWIN)


if __name__ == "__main__":
    try:
        target = sys.argv[1] if len(sys.argv) > 1 else "D:\\Lumen Engine"
        if not os.path.isfile(os.path.join(target, "install.json")):
            target = "C:\\Lumen Engine"
        if not os.path.isfile(os.path.join(target, "install.json")):
            raise RuntimeError("Lumen Engine kurulumunu D:\\Lumen Engine veya C:\\Lumen Engine konumunda bulamadım. update.bat içine kurulum yolunu parametre olarak ver.")
        run(target)
    except Exception as e:
        log("Güncelleme tamamlanamadı: " + str(e))
        sys.exit(1)
