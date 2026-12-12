# -*- coding: utf-8 -*-
"""Lumen Engine tek dosyalık Windows kurulum sihirbazı.
Derleme: build_setup.bat (PyInstaller --onefile --windowed).
"""
import os, sys, json, time, shutil, queue, threading, subprocess, urllib.request, tempfile, traceback
import tkinter as tk
from tkinter import filedialog, messagebox

APP_NAME = "Lumen Engine"
PYTHON_URL = "https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BG = "#111722"
PANEL = "#1b2433"
TEXT = "#f3f6ff"
MUTED = "#aab6cc"
ACCENT = "#8998ff"


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def appdata():
    return os.environ.get("APPDATA") or os.path.expanduser("~")


def size_bytes(folder):
    total = 0
    for root, _, files in os.walk(folder):
        for name in files:
            try: total += os.path.getsize(os.path.join(root, name))
            except OSError: pass
    return total


def fmt_mb(n):
    return "%s MB" % format(max(0, int(round(n))), ",").replace(",", ".")


def find_python():
    for v in ("3.12", "3.13", "3.11", "3.10"):
        try:
            p = subprocess.check_output(["py", "-" + v, "-c", "import sys;print(sys.executable)"],
                                         stderr=subprocess.DEVNULL, creationflags=NOWIN, text=True, timeout=8).strip()
            if p and os.path.isfile(p): return p
        except Exception: pass
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python312", "python.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python313", "python.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python311", "python.exe"),
        r"C:\Python312\python.exe", r"C:\Program Files\Python312\python.exe"
    ]
    return next((x for x in candidates if os.path.isfile(x)), None)


def find_csc():
    win = os.environ.get("WINDIR", r"C:\Windows")
    for fw in ("Framework64", "Framework"):
        c = os.path.join(win, "Microsoft.NET", fw, "v4.0.30319", "csc.exe")
        if os.path.isfile(c): return c
    return None


class Installer:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(APP_NAME + " Kurulum")
        width, height = 790, 570
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = max(0, (sw - width) // 2), max(0, (sh - height) // 2)
        self.root.geometry("%dx%d+%d+%d" % (width, height, x, y))
        self.root.resizable(False, False)
        self.root.overrideredirect(True)
        self.root.configure(bg="#ff00ff")
        try: self.root.wm_attributes("-transparentcolor", "#ff00ff")
        except Exception: self.root.configure(bg=BG)
        self._round_native()
        self._drag = (0, 0)
        self.messages = queue.Queue()
        self.state = {"done": False, "error": "", "pct": 0, "step": "Hazırlanıyor"}
        self.payload = resource_path("payload")
        self.required_base = max(550, int(size_bytes(self.payload) / 1048576) + 480)
        default_drive = "D:\\" if os.path.isdir("D:\\") else "C:\\"
        self.path_var = tk.StringVar(value=os.path.join(default_drive, "Lumen Engine"))
        self.desktop_var = tk.BooleanVar(value=True)
        self._build()
        self.show_page("welcome")
        self.root.after(120, self._poll)

    def _round_native(self):
        def apply():
            try:
                import ctypes
                hwnd = self.root.winfo_id()
                pref = ctypes.c_int(2)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            except Exception: pass
        self.root.after(250, apply)

    def _build(self):
        shell = tk.Frame(self.root, bg=BG, highlightbackground="#38435b", highlightthickness=1)
        shell.place(x=0, y=0, relwidth=1, relheight=1)
        bar = tk.Frame(shell, bg=BG, height=46)
        bar.pack(fill="x")
        bar.bind("<Button-1>", self._start_drag); bar.bind("<B1-Motion>", self._drag_window)
        logo_path = os.path.join(self.payload, "engine", "ui", "logo.png")
        try:
            self.logo = tk.PhotoImage(file=logo_path).subsample(4, 4)
            tk.Label(bar, image=self.logo, bg=BG).pack(side="left", padx=(17, 8), pady=5)
        except Exception:
            tk.Label(bar, text="L", fg=ACCENT, bg=BG, font=("Segoe UI", 19, "bold")).pack(side="left", padx=18)
        tk.Label(bar, text="LUMEN ENGINE  /  KURULUM", fg=TEXT, bg=BG, font=("Segoe UI", 9, "bold")).pack(side="left")
        close = tk.Button(bar, text="×", command=self.root.destroy, bg=BG, fg=MUTED,
                          activebackground="#a83c52", activeforeground="white", bd=0,
                          font=("Segoe UI", 19), width=3, cursor="hand2")
        close.pack(side="right", padx=7, pady=4)
        close.bind("<Enter>", lambda e: close.configure(bg="#a83c52", fg="white"))
        close.bind("<Leave>", lambda e: close.configure(bg=BG, fg=MUTED))
        self.body = tk.Frame(shell, bg=BG)
        self.body.pack(fill="both", expand=True, padx=32, pady=(12, 26))
        self.pages = {}
        self._welcome_page()
        self._location_page()
        self._progress_page()
        self._done_page()

    def _start_drag(self, e): self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())
    def _drag_window(self, e): self.root.geometry("+%d+%d" % (e.x_root - self._drag[0], e.y_root - self._drag[1]))

    def card(self, parent=None):
        return tk.Frame(parent or self.body, bg=PANEL, highlightbackground="#334159", highlightthickness=1)

    def heading(self, parent, title, sub):
        tk.Label(parent, text=title, bg=PANEL, fg=TEXT, font=("Segoe UI", 23, "bold")).pack(anchor="w", padx=28, pady=(26, 7))
        tk.Label(parent, text=sub, bg=PANEL, fg=MUTED, font=("Segoe UI", 10), wraplength=640, justify="left").pack(anchor="w", padx=28)

    def button(self, parent, label, command, primary=False):
        return tk.Button(parent, text=label, command=command, bd=0, relief="flat", cursor="hand2",
                         bg=ACCENT if primary else "#293449", fg="#101624" if primary else TEXT,
                         activebackground="#aeb8ff" if primary else "#394861", activeforeground="#101624" if primary else TEXT,
                         font=("Segoe UI", 10, "bold"), padx=21, pady=10)

    def _welcome_page(self):
        frame = self.card(); self.pages["welcome"] = frame
        self.heading(frame, "Lumen Engine kurulumu", "Lumen Engine'i bilgisayarına güvenli şekilde kur. Kurulum konumunu seçebilir, gerekli disk alanını önceden kontrol edebilirsin.")
        tk.Label(frame, text="LUMEN ENGINE", bg=PANEL, fg="#d9defe", font=("Segoe UI", 17, "bold")).pack(anchor="w", padx=28, pady=(40, 5))
        tk.Label(frame, text="Türkçe • Esnek • Kişiselleştirilebilir", bg=PANEL, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w", padx=28)
        bottom = tk.Frame(frame, bg=PANEL); bottom.pack(side="bottom", fill="x", padx=28, pady=25)
        tk.Label(bottom, text="Sürüm 0.3", bg=PANEL, fg=MUTED).pack(side="left")
        self.button(bottom, "Devam et", lambda: self.show_page("location"), True).pack(side="right")
        frame.pack(fill="both", expand=True)

    def _location_page(self):
        frame = self.card(); self.pages["location"] = frame
        self.heading(frame, "Kurulum konumu", "Kurulum dosyaları seçtiğin konuma kopyalanacak. Önerilen konum D:\\Lumen Engine.")
        area = tk.Frame(frame, bg=PANEL); area.pack(fill="x", padx=28, pady=(26, 4))
        tk.Label(area, text="Kurulum klasörü", bg=PANEL, fg=TEXT, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        row = tk.Frame(area, bg=PANEL); row.pack(fill="x", pady=8)
        ent = tk.Entry(row, textvariable=self.path_var, bg="#101724", fg=TEXT, insertbackground=TEXT,
                       relief="flat", highlightthickness=1, highlightbackground="#44516a", font=("Segoe UI", 10))
        ent.pack(side="left", fill="x", expand=True, ipady=9, padx=(0, 9))
        self.button(row, "Gözat", self._browse).pack(side="right")
        self.space_text = tk.Label(area, text="Disk alanı kontrol ediliyor…", bg=PANEL, fg=MUTED, justify="left", font=("Segoe UI", 10))
        self.space_text.pack(anchor="w", pady=(14, 9))
        self.space_choice = tk.Label(area, text="", bg=PANEL, fg="#d9e0f2", font=("Segoe UI", 10, "bold"))
        self.space_choice.pack(anchor="w", pady=3)
        self.button(area, "Evet, alan yeterli", self._confirm_space, True).pack(side="left", pady=18)
        self.button(area, "Hayır", lambda: self.show_page("welcome")).pack(side="left", padx=10, pady=18)
        tk.Checkbutton(area, text="Masaüstüne kısayol oluştur", variable=self.desktop_var, bg=PANEL, fg=TEXT,
                       selectcolor="#101724", activebackground=PANEL, activeforeground=TEXT).pack(anchor="w", pady=(4, 0))
        self.install_button = self.button(area, "Kurulumu başlat", self._start_install, True)
        self.install_button.pack(anchor="e", pady=(13, 20))
        frame.pack(fill="both", expand=True)
        self.path_var.trace_add("write", lambda *_: self.root.after(250, self.refresh_space))
        self.root.after(300, self.refresh_space)

    def _progress_page(self):
        frame = self.card(); self.pages["progress"] = frame
        self.heading(frame, "Lumen hazırlanıyor", "Kurulum arka planda ilerler. Bu pencerenin altındaki kayıtlar yalnızca durum bilgisidir.")
        self.step_label = tk.Label(frame, text="Hazırlanıyor…", bg=PANEL, fg=TEXT, font=("Segoe UI", 11, "bold"))
        self.step_label.pack(anchor="w", padx=28, pady=(32, 10))
        self.percent_label = tk.Label(frame, text="0%", bg=PANEL, fg=MUTED, font=("Segoe UI", 10))
        self.percent_label.pack(anchor="e", padx=28)
        self.canvas = tk.Canvas(frame, height=10, bg="#2a3447", highlightthickness=0)
        self.canvas.pack(fill="x", padx=28, pady=5)
        self.bar = self.canvas.create_rectangle(0, 0, 0, 10, fill=ACCENT, outline="")
        self.log_box = tk.Text(frame, height=8, bg="#111927", fg="#e2e8f7", insertbackground=TEXT,
                               relief="flat", font=("Consolas", 9), wrap="word", state="disabled")
        self.log_box.pack(fill="both", expand=True, padx=28, pady=(18, 25))
        frame.pack(fill="both", expand=True)

    def _done_page(self):
        frame = self.card(); self.pages["done"] = frame
        self.heading(frame, "Kurulum tamamlandı", "Lumen Engine hazır. Masaüstü kısayolunu da oluşturduk (seçtiysen).")
        tk.Label(frame, text="✓", bg=PANEL, fg="#6de5a5", font=("Segoe UI", 56, "bold")).pack(pady=(52, 10))
        bottom = tk.Frame(frame, bg=PANEL); bottom.pack(side="bottom", pady=28)
        self.button(bottom, "Kapat", self.root.destroy).pack(side="left", padx=8)
        self.button(bottom, "Lumen Engine'i başlat", self._launch, True).pack(side="left", padx=8)
        frame.pack(fill="both", expand=True)

    def show_page(self, name):
        for page in self.pages.values(): page.pack_forget()
        self.pages[name].pack(fill="both", expand=True)

    def _browse(self):
        path = filedialog.askdirectory(initialdir=os.path.dirname(self.path_var.get()) or os.path.expanduser("~"))
        if path: self.path_var.set(os.path.join(path, "Lumen Engine"))

    def refresh_space(self):
        path = self.path_var.get().strip() or os.path.expanduser("~")
        probe = path
        while probe and not os.path.exists(probe):
            parent = os.path.dirname(probe)
            if parent == probe: break
            probe = parent
        try:
            free = shutil.disk_usage(probe or os.path.expanduser("~")).free / 1048576
            need = self.required_base + (90 if not find_python() else 0)
            remaining = free - need
            enough = remaining >= 0
            self.space_text.configure(text="Gerekli alan: %s     Boş alan: %s     Kurulum sonrası tahmini: %s" %
                                      (fmt_mb(need), fmt_mb(free), fmt_mb(max(0, remaining))), fg="#8fe2b0" if enough else "#ff9b9b")
            self.space_choice.configure(text="Disk alanı yeterli görünüyor." if enough else "Seçilen sürücüde yeterli alan yok.",
                                         fg="#8fe2b0" if enough else "#ff9b9b")
            self.install_button.configure(state="normal" if enough else "disabled")
            self._space_ok = enough
        except Exception as ex:
            self.space_text.configure(text="Disk alanı okunamadı: " + str(ex), fg="#ff9b9b")
            self.install_button.configure(state="disabled"); self._space_ok = False

    def _confirm_space(self):
        self.refresh_space()
        if not self._space_ok:
            messagebox.showwarning(APP_NAME, "Seçilen sürücüde yeterli boş alan yok.", parent=self.root); return
        messagebox.showinfo(APP_NAME, "Evet. Kurulum için gerekli boş alan mevcut.", parent=self.root)

    def _emit(self, pct, text): self.messages.put(("progress", pct, text))
    def _log(self, text): self.messages.put(("log", text))

    def _run_cmd(self, cmd, title, progress=None):
        self._log(title)
        startup = None
        if os.name == "nt":
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 0
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", creationflags=NOWIN,
                                startupinfo=startup, bufsize=1)
        last_lines = []
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            last_lines.append(line)
            if len(last_lines) > 12:
                last_lines.pop(0)
            self._log(line[:200])
            if progress:
                progress(line)
        code = proc.wait()
        if code != 0:
            raise RuntimeError(title + " başarısız: " + " | ".join(last_lines[-5:])[-700:])

    def _download_file(self, url, destination, start_pct, end_pct, label):
        request = urllib.request.Request(url, headers={"User-Agent": "LumenEngine-Setup/0.3"})
        with urllib.request.urlopen(request, timeout=45) as response, open(destination, "wb") as out:
            total = int(response.headers.get("Content-Length", 0))
            downloaded = 0
            last_pct = -1
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                frac = min(1.0, downloaded / total) if total else 0.0
                pct = int(start_pct + (end_pct - start_pct) * frac)
                if pct != last_pct:
                    self._emit(pct, "%s · %s / %s" % (label, fmt_mb(downloaded / 1048576),
                                                       fmt_mb(total / 1048576) if total else "?"))
                    last_pct = pct
        if os.path.getsize(destination) < 1024 * 1024:
            raise RuntimeError("İndirilen kurulum dosyası eksik görünüyor.")

    def _install_worker(self):
        try:
            target = os.path.abspath(self.path_var.get().strip())
            os.makedirs(target, exist_ok=True)
            for i, name in enumerate(("engine", "tools", "assets", "install_update")):
                src, dst = os.path.join(self.payload, name), os.path.join(target, name)
                if os.path.isdir(src):
                    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                self._emit(5 + i * 4, name + " dosyaları hazırlanıyor…")
            py = find_python()
            if not py:
                self._emit(23, "Python kurulumu indiriliyor…")
                setup = os.path.join(tempfile.gettempdir(), "lumen_python_313.exe")
                self._download_file(PYTHON_URL, setup, 23, 30, "Python 3.13.17 indiriliyor")
                self._run_cmd([setup, "/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_launcher=1", "Include_test=0"], "Python kurulumu",
                              lambda line: self._emit(30, "Python kurulumu tamamlanıyor…"))
                py = find_python()
            if not py: raise RuntimeError("Python 3.10–3.13 bulunamadı veya kurulamadı.")
            venv = os.path.join(target, "runtime", "venv")
            vpy = os.path.join(venv, "Scripts", "python.exe")
            if not os.path.isfile(vpy):
                self._emit(31, "Python çalışma ortamı hazırlanıyor…")
                self._run_cmd([py, "-m", "venv", venv], "Sanal Python ortamı")
            self._emit(43, "Gerekli arayüz bileşenleri indiriliyor…")
            self._run_cmd([vpy, "-m", "pip", "install", "--disable-pip-version-check", "pywebview"], "pywebview kurulumu",
                          lambda line: self._emit(43, "Arayüz bileşenleri indiriliyor ve kuruluyor…"))
            pythonw = os.path.join(venv, "Scripts", "pythonw.exe")
            branded_python = os.path.join(venv, "Scripts", "Lumen Engine.exe")
            if not os.path.isfile(pythonw):
                raise RuntimeError("Python pencere başlatıcısı bulunamadı.")
            shutil.copy2(pythonw, branded_python)
            self._emit(76, "Windows WebView bileşeni kontrol ediliyor…")
            try:
                subprocess.run(["winget", "install", "--id", "Microsoft.EdgeWebView2Runtime", "-e", "--silent",
                                "--accept-package-agreements", "--accept-source-agreements"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN, timeout=120)
            except Exception: pass
            self._emit(83, "Lumen Engine başlatıcısı hazırlanıyor…")
            csc = find_csc()
            launcher = os.path.join(target, "tools", "Launcher.cs")
            ico = os.path.join(target, "assets", "logo.ico")
            if csc and os.path.isfile(launcher):
                self._run_cmd([csc, "/nologo", "/target:winexe", "/out:" + os.path.join(target, "Lumen.exe"),
                               "/win32icon:" + ico, "/r:System.Windows.Forms.dll", launcher], "Lumen.exe derleme")
            else:
                self._log("Bilgi: Windows C# derleyicisi bulunamadı; Lumen Engine başlatıcısı doğrudan kullanılacak.")
            self._emit(91, "Kısayollar ve kurulum kaydı hazırlanıyor…")
            info = {"version": "0.3", "path": target, "installed_at": time.time()}
            with open(os.path.join(target, "install.json"), "w", encoding="utf-8") as f: json.dump(info, f, indent=2)
            self._create_shortcuts(target, venv, self.desktop_var.get())
            self._emit(100, "Kurulum tamamlandı.")
            self.messages.put(("done", target))
        except Exception as ex:
            self.messages.put(("error", str(ex), traceback.format_exc()))

    def _create_shortcuts(self, target, venv, desktop):
        exe = os.path.join(target, "Lumen.exe")
        pyw = os.path.join(venv, "Scripts", "Lumen Engine.exe")
        if not os.path.isfile(pyw):
            pyw = os.path.join(venv, "Scripts", "pythonw.exe")
        main = os.path.join(target, "engine", "main.py")
        ico = os.path.join(target, "assets", "logo.ico")
        if os.path.isfile(exe):
            target_path, args = exe, ""
        else:
            target_path, args = pyw, '"%s"' % main
        ps = "$w=New-Object -ComObject WScript.Shell;"
        places = ["[Environment]::GetFolderPath('Programs')"]
        if desktop: places.append("[Environment]::GetFolderPath('Desktop')")
        for place in places:
            ps += ("$s=$w.CreateShortcut((Join-Path (%s) 'Lumen Engine.lnk'));$s.TargetPath='%s';$s.Arguments='%s';"
                   "$s.WorkingDirectory='%s';$s.IconLocation='%s';$s.Description='Lumen Engine';$s.Save();") % (
                       place, target_path.replace("'", "''"), args.replace("'", "''"), target.replace("'", "''"), ico.replace("'", "''"))
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN, timeout=60)

    def _start_install(self):
        self.refresh_space()
        if not self._space_ok:
            messagebox.showwarning(APP_NAME, "Disk alanı yeterli değil.", parent=self.root); return
        self.show_page("progress")
        threading.Thread(target=self._install_worker, daemon=True).start()

    def _poll(self):
        try:
            while True:
                msg = self.messages.get_nowait()
                if msg[0] == "progress":
                    _, pct, text = msg
                    self.canvas.coords(self.bar, 0, 0, int(700 * pct / 100), 10)
                    self.percent_label.configure(text="%d%%" % pct); self.step_label.configure(text=text)
                elif msg[0] == "log":
                    self.log_box.configure(state="normal"); self.log_box.insert("end", msg[1] + "\n")
                    self.log_box.see("end"); self.log_box.configure(state="disabled")
                elif msg[0] == "done":
                    self.target = msg[1]; self.show_page("done")
                elif msg[0] == "error":
                    _, error, detail = msg
                    log = os.path.join(appdata(), "LumenEngine", "installer-error.log")
                    os.makedirs(os.path.dirname(log), exist_ok=True)
                    with open(log, "a", encoding="utf-8") as f: f.write(detail + "\n")
                    messagebox.showerror(APP_NAME, error + "\n\nKayıt: " + log, parent=self.root)
                    self.show_page("location")
        except queue.Empty: pass
        if self.root.winfo_exists(): self.root.after(150, self._poll)

    def _launch(self):
        exe = os.path.join(self.target, "Lumen.exe")
        pyw = os.path.join(self.target, "runtime", "venv", "Scripts", "Lumen Engine.exe")
        if not os.path.isfile(pyw):
            pyw = os.path.join(self.target, "runtime", "venv", "Scripts", "pythonw.exe")
        main = os.path.join(self.target, "engine", "main.py")
        try:
            if os.path.isfile(exe): subprocess.Popen([exe], cwd=self.target, creationflags=NOWIN)
            else: subprocess.Popen([pyw, main], cwd=self.target, creationflags=NOWIN)
            self.root.destroy()
        except Exception as ex: messagebox.showerror(APP_NAME, str(ex), parent=self.root)

    def run(self): self.root.mainloop()


if __name__ == "__main__":
    Installer().run()
