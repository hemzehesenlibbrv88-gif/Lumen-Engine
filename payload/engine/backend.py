# -*- coding: utf-8 -*-
"""Lumen Engine arka ucu: proje yönetimi, paylaşım, build, sürümler."""
import json, os, py_compile, queue, re, shutil, socket, subprocess, sys, threading, time, uuid
import urllib.request, zipfile
from urllib.parse import urlparse

import relay

ENGINE_VERSION = "0.3"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ALL = ["view", "edit", "script", "manage"]
_SAFE = re.compile(r"[^\w\-. ]+", re.UNICODE)

TEMPLATES = {
    "py": '"""Lumen Python scripti"""\n\n\nclass Oyuncu:\n    hiz = 320\n\n    def on_start(self):\n        print("Merhaba Lumen!")\n\n    def on_update(self, dt):\n        pass\n',
    "cs": 'using System;\n\npublic class Oyuncu\n{\n    public float Hiz = 320f;\n\n    public void OnStart()\n    {\n        Console.WriteLine("Merhaba Lumen!");\n    }\n\n    public void OnUpdate(float dt)\n    {\n    }\n}\n',
}


def safe(name, default="Proje"):
    n = _SAFE.sub("", name or "").strip().strip(".")
    return n[:60] or default


def rid():
    return uuid.uuid4().hex[:8]


def default_data(pid, name):
    return {
        "id": pid, "name": name, "engine": ENGINE_VERSION, "created": time.time(), "activeScene": "main",
        "scenes": [{"id": "main", "name": "Ana Sahne", "objects": []}],
        "scripts": [],
    }


class Api:
    """pywebview js_api. Durum '_' ile başlayan alanlarda tutulur (JS'e açılmaz)."""

    def __init__(self, engine_dir):
        self._engine = engine_dir
        self._root = os.path.dirname(engine_dir)
        self._tools = os.path.join(self._root, "tools")
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        self._data = os.path.join(base, "LumenEngine")
        os.makedirs(self._data, exist_ok=True)
        self._install_update = os.path.join(self._root, "install_update")
        os.makedirs(self._install_update, exist_ok=True)
        self._update_task_lock = threading.RLock()
        self._update_task = {"state": "idle", "percent": 0, "message": "", "error": ""}
        self._lock = threading.RLock()
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self._sync_q = queue.Queue(maxsize=100)
        self._sync_offline = False
        threading.Thread(target=self._sync_worker, daemon=True, name="LumenServerSync").start()
        self._srv = None
        s = self._jload("settings.json", {})
        s.setdefault("user_id", uuid.uuid4().hex)
        s.setdefault("legacy_user_id", s.get("user_id"))
        s.setdefault("legacy_migrated", False)
        s.setdefault("user_name", os.environ.get("USERNAME") or os.environ.get("USER") or "Kullanıcı")
        s.setdefault("relay", "http://127.0.0.1:%d" % relay.PORT)
        self._s = s
        self._jsave("settings.json", s)
        self._projects = self._jload("projects.json", [])
        self._start_relay()

    # ---------- yardımcılar ----------
    def _jload(self, name, default):
        try:
            with open(os.path.join(self._data, name), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default

    def _jsave(self, name, obj):
        p = os.path.join(self._data, name)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(p + ".tmp", p)

    def _save_projects(self):
        self._jsave("projects.json", self._projects)

    def _entry(self, pid):
        for e in self._projects:
            if e["id"] == pid:
                return e
        return None

    def _pfile(self, e):
        return os.path.join(e["path"], "project.lumen.json")

    def _read(self, e):
        with open(self._pfile(e), "r", encoding="utf-8") as f:
            return json.load(f)

    def _write(self, e, data):
        os.makedirs(os.path.join(e["path"], "scripts"), exist_ok=True)
        os.makedirs(os.path.join(e["path"], "assets"), exist_ok=True)
        p = self._pfile(e)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(p + ".tmp", p)
        sd = os.path.join(e["path"], "scripts")
        keep = set()
        for sc in data.get("scripts", []):
            fn = safe(sc["name"], "script." + sc["lang"])
            keep.add(fn)
            with open(os.path.join(sd, fn), "w", encoding="utf-8", newline="\n") as f:
                f.write(sc.get("code", ""))
        for fn in os.listdir(sd):
            if fn not in keep and fn.lower().endswith((".py", ".cs")):
                try:
                    os.remove(os.path.join(sd, fn))
                except OSError:
                    pass
        e["modified"] = time.time()
        self._save_projects()

    def _rpc(self, path, payload, timeout=6):
        url = self._s["relay"].rstrip("/") + path
        try:
            payload = dict(payload or {})
            token = self._s.get("session_token")
            if token:
                payload.setdefault("session_token", token)
            req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
            with self._opener.open(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as ex:
            return {"error": "Sunucuya ulaşılamadı (%s)" % ex, "offline": True}

    def _start_relay(self):
        try:
            u = urlparse(self._s["relay"])
            if u.hostname not in ("127.0.0.1", "localhost") or self._srv:
                return
            relay.init(os.path.join(self._data, "relay_data.json"))
            self._srv = relay.make_server(u.port or relay.PORT)
            threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        except OSError:
            self._srv = None  # port zaten kullanımda: başka bir Lumen sunucusu olabilir

    def _ips(self):
        try:
            return [i for i in socket.gethostbyname_ex(socket.gethostname())[2] if not i.startswith("127.")]
        except Exception:
            return []

    # ---------- genel ----------
    def boot(self):
        first_run_password = None
        auth = self._rpc("/account/me", {}, 4) if self._s.get("session_token") else {}
        user = auth.get("user") if auth.get("ok") else None
        if user:
            self._s["user_id"] = user["id"]
            self._s["user_name"] = user["full_name"]
            self._s["account_cache"] = user
            self._jsave("settings.json", self._s)
        elif auth.get("offline") and self._s.get("session_token") and self._s.get("account_cache"):
            # Ağ kesintisinde yerel projeler kullanılabilir; sunucuya ait işlemler çevrimdışı kalır.
            user = self._s["account_cache"]
        elif self._s.get("session_token"):
            self._s.pop("session_token", None)
            self._s.pop("account_cache", None)
            self._s["legacy_migrated"] = False
            self._s["user_id"] = uuid.uuid4().hex
            self._jsave("settings.json", self._s)
        if not user:
            initial_password = relay.peek_initial_admin_password()
            if initial_password:
                auth = self._rpc("/account/login", {
                    "identifier": "admin", "password": initial_password,
                }, 4)
                if auth.get("error") or not auth.get("user"):
                    return {"error": auth.get("error", "İlk yönetici oturumu açılamadı.")}
                self._accept_auth(auth)
                relay.take_initial_admin_password()
                user = auth["user"]
                first_run_password = initial_password
        return {"user_id": self._s["user_id"], "user_name": self._s.get("user_name", "Kullanıcı"),
                "relay": self._s["relay"], "version": ENGINE_VERSION, "ips": self._ips(),
                "port": relay.PORT, "default_dir": os.path.join(os.path.expanduser("~"), "Documents", "Lumen Projects"),
                "hosting": bool(self._srv), "authenticated": bool(user), "user": user,
                "first_run_password": first_run_password}

    def _accept_auth(self, r):
        if r.get("error") or not r.get("token") or not r.get("user"):
            return r
        self._s["session_token"] = r["token"]
        self._sync_offline = False
        self._s["user_id"] = r["user"]["id"]
        self._s["user_name"] = r["user"]["full_name"]
        self._s["account_cache"] = r["user"]
        if not self._s.get("legacy_migrated") and not r["user"].get("must_change_password"):
            legacy = self._s.get("legacy_user_id", "")
            moved = self._rpc("/account/migrate-legacy", {"legacy_user_id": legacy}, 5)
            if moved.get("ok"):
                self._s["legacy_migrated"] = True
        self._jsave("settings.json", self._s)
        return {"ok": True, "user": r["user"]}

    def register_account(self, email, first_name, last_name, dob, password):
        r = self._rpc("/account/register", {"email": email, "first_name": first_name,
                         "last_name": last_name, "dob": dob, "password": password}, 20)
        return self._accept_auth(r)

    def login_account(self, identifier, password):
        r = self._rpc("/account/login", {"identifier": identifier, "password": password}, 20)
        return self._accept_auth(r)

    def recover_account(self, identifier, dob, last_name, new_password):
        return self._rpc("/account/recover", {"identifier": identifier, "dob": dob,
                         "last_name": last_name, "new_password": new_password}, 20)

    def change_password(self, current_password, new_password):
        r = self._rpc("/account/change-password", {"current_password": current_password,
                         "new_password": new_password}, 20)
        if r.get("ok") and r.get("user"):
            self._s["user_name"] = r["user"]["full_name"]
            self._s["account_cache"] = r["user"]
            self._jsave("settings.json", self._s)
        return r

    def logout_account(self):
        r = self._rpc("/account/logout", {})
        self._s.pop("session_token", None)
        self._s.pop("account_cache", None)
        self._s["user_id"] = uuid.uuid4().hex
        self._s["user_name"] = "Kullanıcı"
        self._jsave("settings.json", self._s)
        return {"ok": True}

    def admin_overview(self):
        return self._rpc("/admin/overview", {}, 10)

    def admin_user_detail(self, user_id):
        return self._rpc("/admin/user", {"user_id": user_id}, 10)

    def admin_project_data(self, user_id, project_id):
        return self._rpc("/admin/project-data", {"user_id": user_id, "project_id": project_id}, 12)

    def admin_user_action(self, user_id, action, value=None):
        return self._rpc("/admin/user-action", {"user_id": user_id, "action": action, "value": value}, 15)

    # ---------- yönetici güncelleme yayın sistemi ----------
    def open_install_update_folder(self):
        os.makedirs(self._install_update, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(self._install_update)
            else:
                subprocess.Popen(["xdg-open", self._install_update])
            return {"ok": True, "path": self._install_update}
        except Exception as ex:
            return {"error": "Klasör açılamadı: %s" % ex, "path": self._install_update}

    def admin_updates_list(self):
        return self._rpc("/admin/updates/list", {}, 12)

    def admin_publish_update(self, title, version, notes, schedule_at=0):
        if not self._s.get("session_token"):
            return {"error": "Önce yönetici hesabıyla giriş yap."}
        if not os.path.isdir(os.path.join(self._install_update, "engine")):
            return {"error": "install_update klasörüne en azından engine klasörünü koymalısın. Örn: install_update\\engine\\ui\\app.js"}
        package_id = uuid.uuid4().hex
        temp_zip = os.path.join(self._data, "update-%s.zip" % package_id)
        temp_stage = os.path.join(self._data, "update_stage_%s" % package_id)
        try:
            # Her paket mevcut kurulumun tam kopyasıyla başlar; install_update içindekiler üzerine yazılır.
            # Bu sayede yalnızca birkaç dosya değiştirilse bile kullanıcıdaki diğer motor dosyaları korunur.
            os.makedirs(temp_stage, exist_ok=True)
            sources = {"engine": self._engine, "tools": self._tools, "assets": os.path.join(self._root, "assets")}
            for top, source in sources.items():
                if os.path.isdir(source):
                    shutil.copytree(source, os.path.join(temp_stage, top), dirs_exist_ok=True,
                                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
                staged = os.path.join(self._install_update, top)
                if os.path.isdir(staged):
                    shutil.copytree(staged, os.path.join(temp_stage, top), dirs_exist_ok=True,
                                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
            backend_file = os.path.join(temp_stage, "engine", "backend.py")
            if os.path.isfile(backend_file):
                with open(backend_file, "r", encoding="utf-8") as f:
                    code = f.read()
                code, count = re.subn(r"ENGINE_VERSION\s*=\s*['\"][^'\"]+['\"]",
                                      'ENGINE_VERSION = "%s"' % version, code, count=1)
                if count:
                    with open(backend_file, "w", encoding="utf-8", newline="\n") as f:
                        f.write(code)
            versions_file = os.path.join(temp_stage, "engine", "versions.json")
            try:
                with open(versions_file, "r", encoding="utf-8") as f:
                    versions = json.load(f)
                versions = [v for v in versions if v.get("version") != version]
            except Exception:
                versions = []
            versions.insert(0, {"version": version, "date": time.strftime("%Y-%m-%d"), "available": True,
                                "size_mb": 0, "notes": str(notes or "")[:500]})
            with open(versions_file, "w", encoding="utf-8") as f:
                json.dump(versions, f, ensure_ascii=False, indent=2)
            with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for top in ("engine", "tools", "assets"):
                    folder = os.path.join(temp_stage, top)
                    if not os.path.isdir(folder):
                        continue
                    for root, dirs, files in os.walk(folder):
                        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
                        for name in files:
                            if name.endswith((".pyc", ".pyo")):
                                continue
                            full = os.path.join(root, name)
                            arc = os.path.relpath(full, temp_stage).replace("\\", "/")
                            zf.write(full, arc)
            size = os.path.getsize(temp_zip)
            if size < 50 or size > 200 * 1024 * 1024:
                return {"error": "Paket boyutu 50 bayt ile 200 MB arasında olmalı."}
            with open(temp_zip, "rb") as src:
                data = src.read()
            url = self._s["relay"].rstrip("/") + "/admin/update-package/" + package_id
            req = urllib.request.Request(url, data=data, method="PUT", headers={
                "Content-Type": "application/zip", "X-Lumen-Session": self._s.get("session_token", "")
            })
            with self._opener.open(req, timeout=180) as response:
                uploaded = json.loads(response.read().decode("utf-8"))
            if uploaded.get("error"):
                return uploaded
            result = self._rpc("/admin/updates/publish", {
                "package_id": package_id, "title": title, "version": version,
                "notes": notes, "schedule_at": float(schedule_at or 0)
            }, 30)
            if result.get("ok"):
                archive_dir = os.path.join(self._data, "published_staging", package_id)
                try:
                    os.makedirs(os.path.dirname(archive_dir), exist_ok=True)
                    if os.path.isdir(self._install_update):
                        shutil.move(self._install_update, archive_dir)
                    os.makedirs(self._install_update, exist_ok=True)
                    with open(os.path.join(self._install_update, "README.txt"), "w", encoding="utf-8") as f:
                        f.write("Yeni yayın dosyalarını engine, tools ve assets klasörleri olarak buraya yerleştir.\\n")
                except Exception:
                    pass
            return result
        except Exception as ex:
            return {"error": "Güncelleme yayımlanamadı: %s" % ex}
        finally:
            try:
                if os.path.exists(temp_zip):
                    os.remove(temp_zip)
                if os.path.isdir(temp_stage):
                    shutil.rmtree(temp_stage, ignore_errors=True)
            except OSError:
                pass

    def admin_update_schedule(self, update_id, schedule_at):
        return self._rpc("/admin/updates/schedule", {"update_id": update_id,
                         "schedule_at": float(schedule_at or 0)}, 12)

    def admin_update_cancel(self, update_id):
        return self._rpc("/admin/updates/cancel", {"update_id": update_id}, 12)

    def check_updates(self):
        result = self._rpc("/updates/check", {"current_version": ENGINE_VERSION}, 12)
        if result.get("available") and result.get("update"):
            update = result["update"]
            state = self._jload("update_state.json", {})
            postponed = state.get(update["id"], 0)
            if postponed and postponed > time.time():
                return {"ok": True, "available": False, "postponed": True,
                        "until": postponed, "update": update}
        return result

    def defer_update(self, update_id, hours=24):
        state = self._jload("update_state.json", {})
        state[str(update_id)] = time.time() + max(1, min(int(hours or 24), 24 * 30)) * 3600
        self._jsave("update_state.json", state)
        return {"ok": True, "until": state[str(update_id)]}

    def update_task_status(self):
        with self._update_task_lock:
            return dict(self._update_task)

    def install_update(self, update_id, version=""):
        with self._update_task_lock:
            if self._update_task.get("state") in ("downloading", "applying"):
                return {"error": "Güncelleme zaten devam ediyor."}
            self._update_task = {"state": "downloading", "percent": 0, "message": "Güncelleme paketi indiriliyor…", "error": ""}
        threading.Thread(target=self._download_and_apply_update, args=(str(update_id), str(version)),
                         daemon=True, name="LumenUpdateInstaller").start()
        return {"ok": True}

    def _download_and_apply_update(self, update_id, version):
        archive = os.path.join(self._data, "pending-update-%s.zip" % update_id)
        try:
            url = self._s["relay"].rstrip("/") + "/updates/file/" + update_id
            req = urllib.request.Request(url, headers={"X-Lumen-Session": self._s.get("session_token", "")})
            with self._opener.open(req, timeout=180) as response, open(archive + ".tmp", "wb") as dst:
                total = int(response.headers.get("Content-Length", 0))
                got = 0
                while True:
                    chunk = response.read(1024 * 512)
                    if not chunk: break
                    dst.write(chunk); got += len(chunk)
                    pct = 5 + (75 * got / total if total else 0)
                    with self._update_task_lock:
                        self._update_task.update(percent=min(80, int(pct)), message="Paket indiriliyor…")
            os.replace(archive + ".tmp", archive)
            with zipfile.ZipFile(archive, "r") as zf:
                names = [n for n in zf.namelist() if not n.endswith("/")]
                if not names or not all(n.replace("\\", "/").split("/")[0] in ("engine", "tools", "assets")
                                        and ".." not in n.replace("\\", "/").split("/") for n in names):
                    raise RuntimeError("Güncelleme paketi güvenli bir Lumen yapısında değil.")
                bad = zf.testzip()
                if bad: raise RuntimeError("ZIP paketi bozuk: " + bad)
            runner = os.path.join(self._tools, "update_runner.py")
            pythonw = os.path.join(self._root, "runtime", "venv", "Scripts", "pythonw.exe")
            if not os.path.isfile(runner) or not os.path.isfile(pythonw):
                raise RuntimeError("Güncelleme aracı veya Python ortamı eksik. Tam kurulum paketini onar.")
            with self._update_task_lock:
                self._update_task.update(state="applying", percent=90, message="Lumen güvenli şekilde yeniden başlatılıyor…")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen([pythonw, runner, "--parent-pid", str(os.getpid()), "--root", self._root,
                              "--archive", archive, "--version", version], cwd=self._root, creationflags=flags,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            with self._update_task_lock:
                self._update_task.update(state="restarting", percent=100, message="Güncelleme uygulanıyor. Uygulama yeniden açılacak.")
            time.sleep(1.0)
            try:
                import webview
                if webview.windows:
                    webview.windows[0].destroy()
            except Exception:
                pass
        except Exception as ex:
            try:
                if os.path.exists(archive + ".tmp"): os.remove(archive + ".tmp")
            except OSError: pass
            with self._update_task_lock:
                self._update_task.update(state="error", message="Güncelleme başarısız oldu.", error=str(ex))

    def _sync_worker(self):
        while True:
            item = self._sync_q.get()
            try:
                if item is None:
                    return
                path, payload = item
                if not self._sync_offline:
                    result = self._rpc(path, payload, 4)
                    if result.get("offline"):
                        self._sync_offline = True
            except Exception:
                self._sync_offline = True
            finally:
                self._sync_q.task_done()

    def _queue_server_call(self, path, payload):
        if not self._s.get("session_token") or self._sync_offline:
            return {"offline": True}
        try:
            # Gönderilen veriyi kuyrukta değişmeyecek biçimde kopyala.
            frozen = json.loads(json.dumps(payload, ensure_ascii=False))
            self._sync_q.put_nowait((path, frozen))
            return {"queued": True}
        except queue.Full:
            return {"offline": True, "error": "Sunucu eşitleme kuyruğu dolu; yerel kayıt korundu."}
        except Exception as ex:
            return {"offline": True, "error": str(ex)}

    def _audit(self, action, project_id="", project_name=""):
        return self._queue_server_call("/audit", {"action": action, "project_id": project_id,
                                         "project_name": project_name})

    def _cloud_save(self, project_id, project_name, data):
        return self._queue_server_call("/project/cloud-save", {"project_id": project_id,
                                         "project_name": project_name, "data": data})

    def get_settings(self):
        return self.boot()

    def set_settings(self, user_name, relay_url):
        old_url = self._s["relay"]
        url = (relay_url or "").strip().rstrip("/")
        if url and not url.startswith("http"):
            url = "http://" + url
        if url and url != old_url:
            if self._srv:
                try:
                    self._srv.shutdown()
                except Exception:
                    pass
                self._srv = None
            self._s["relay"] = url
            self._sync_offline = False
            # Oturumlar sunucuya bağlıdır; başka sunucuya geçince tekrar giriş gerekir.
            self._s.pop("session_token", None)
            self._s.pop("account_cache", None)
            self._s["user_id"] = uuid.uuid4().hex
        self._jsave("settings.json", self._s)
        self._start_relay()
        return self.boot()

    def ping(self):
        r = self._rpc("/ping", {}, 3)
        self._sync_offline = not bool(r.get("ok"))
        return {"ok": bool(r.get("ok")), "error": r.get("error")}

    def pick_folder(self, start=None):
        import webview
        w = webview.windows[0]
        try:
            kind = webview.FileDialog.FOLDER
        except AttributeError:
            kind = webview.FOLDER_DIALOG
        r = w.create_file_dialog(kind, directory=start or "")
        return r[0] if r else None

    def open_folder(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)  # noqa
            else:
                subprocess.Popen(["xdg-open", path])
            return {"ok": True}
        except Exception as ex:
            return {"error": str(ex)}

    # ---------- projeler ----------
    def list_projects(self):
        out = []
        for e in sorted(self._projects, key=lambda x: -x.get("modified", 0)):
            c = dict(e)
            c["exists"] = os.path.exists(self._pfile(e))
            out.append(c)
        return out

    def create_project(self, name, folder):
        name = (name or "").strip()
        if not name:
            return {"error": "Proje adı boş olamaz"}
        if not folder:
            return {"error": "Konum seçmelisin"}
        try:
            pid = uuid.uuid4().hex
            base = os.path.join(folder, safe(name))
            path, n = base, 2
            while os.path.exists(path):
                path = "%s (%d)" % (base, n)
                n += 1
            os.makedirs(path)
            e = {"id": pid, "name": name, "path": path, "shared": False, "role": "owner", "perms": list(ALL),
                 "rev": 0, "created": time.time(), "modified": time.time()}
            project_data = default_data(pid, name)
            self._write(e, project_data)
            self._projects.append(e)
            self._save_projects()
            self._audit("project_create", pid, name)
            self._cloud_save(pid, name, project_data)
            return e
        except Exception as ex:
            return {"error": "Proje oluşturulamadı: %s" % ex}

    def open_project(self, pid):
        e = self._entry(pid)
        if not e:
            return {"error": "Proje bulunamadı"}
        try:
            data = self._read(e)
            self._audit("project_open", pid, e.get("name", ""))
            self._cloud_save(pid, e.get("name", ""), data)
            return {"entry": e, "data": data}
        except Exception as ex:
            return {"error": "Proje dosyası okunamadı: %s" % ex}

    def remove_project(self, pid, delete_files=False):
        e = self._entry(pid)
        if not e:
            return {"ok": True}
        if e.get("shared") and e.get("role") != "owner":
            self._rpc("/project/leave", {"project_id": pid, "user_id": self._s["user_id"]})
        if delete_files:
            shutil.rmtree(e["path"], ignore_errors=True)
        self._audit("project_delete", pid, e.get("name", ""))
        self._projects.remove(e)
        self._save_projects()
        return {"ok": True}

    def save_project(self, pid, data):
        e = self._entry(pid)
        if not e:
            return {"error": "Proje bulunamadı"}
        try:
            with self._lock:
                self._write(e, data)
                cloud = self._cloud_save(pid, e.get("name", ""), data)
                self._audit("project_save", pid, e.get("name", ""))
                if not e.get("shared"):
                    return {"ok": True}
                r = self._rpc("/project/push", {"project_id": pid, "user_id": self._s["user_id"], "data": data})
                if r.get("offline"):
                    return {"ok": True, "offline": True}
                if r.get("error"):
                    return {"error": r["error"]}
                e["rev"] = r["rev"]
                self._save_projects()
                return {"ok": True, "rev": r["rev"]}
        except Exception as ex:
            return {"error": str(ex)}

    # ---------- paylaşım ----------
    def share_receive_start(self, name):
        name = (name or "").strip()
        if not name:
            return {"error": "Adını yazmalısın"}
        return self._rpc("/code/new", {"user_id": self._s["user_id"], "name": name})

    def share_receive_poll(self, code):
        r = self._rpc("/code/poll", {"user_id": self._s["user_id"], "code": code}, 4)
        if r.get("status") != "ready":
            return r
        pid = r["project_id"]
        path = os.path.join(self._data, "shared", pid)
        os.makedirs(path, exist_ok=True)
        old = self._entry(pid)
        if old:
            self._projects.remove(old)
        e = {"id": pid, "name": r["title"], "path": path, "shared": True, "role": r["role"], "perms": r["perms"],
             "owner_name": r.get("owner_name", ""), "rev": 0, "created": time.time(), "modified": time.time()}
        pull = self._rpc("/project/pull", {"project_id": pid, "user_id": self._s["user_id"], "rev": -1,
                                           "activity": "", "active": False})
        if pull.get("error") or "data" not in pull:
            return {"error": pull.get("error") or "Proje verisi alınamadı"}
        e["rev"] = pull["rev"]
        self._write(e, pull["data"])
        self._projects.append(e)
        self._save_projects()
        self._audit("project_share_receive", pid, e.get("name", ""))
        self._cloud_save(pid, e.get("name", ""), pull["data"])
        return {"status": "ready", "project": e}

    def share_send(self, code, pid, role, perms, member_name):
        code = (code or "").strip()
        if not re.fullmatch(r"\d{6}", code):
            return {"error": "Kod 6 haneli olmalı"}
        e = self._entry(pid)
        if not e:
            return {"error": "Proje seçmelisin"}
        try:
            data = self._read(e)
        except Exception as ex:
            return {"error": "Proje okunamadı: %s" % ex}
        r = self._rpc("/code/send", {
            "code": code, "sender_id": self._s["user_id"], "sender_name": self._s["user_name"],
            "project_id": pid, "title": e["name"], "data": data, "role": role, "perms": perms,
            "member_name": (member_name or "").strip()})
        if r.get("error"):
            return r
        e["shared"] = True
        e["rev"] = r.get("rev", 1)
        self._save_projects()
        self._audit("project_share_send", pid, e.get("name", ""))
        return {"ok": True}

    def sync(self, pid, rev, activity, active):
        e = self._entry(pid)
        if not e or not e.get("shared"):
            return {"offline": True}
        r = self._rpc("/project/pull", {"project_id": pid, "user_id": self._s["user_id"], "rev": rev,
                                        "activity": activity or "", "active": bool(active)}, 5)
        if r.get("kicked"):
            self._projects.remove(e)
            self._save_projects()
            return {"kicked": True}
        if r.get("error"):
            return {"offline": True, "error": r["error"]}
        e["role"], e["perms"] = r["role"], r["perms"]
        if "data" in r and r["data"] is not None:
            with self._lock:
                self._write(e, r["data"])
            e["rev"] = r["rev"]
            self._save_projects()
            self._cloud_save(pid, e.get("name", ""), r["data"])
        return r

    def member_set(self, pid, target, name, role, perms):
        return self._rpc("/member/set", {"project_id": pid, "user_id": self._s["user_id"], "target": target,
                                         "name": name, "role": role, "perms": perms})

    def member_kick(self, pid, target):
        return self._rpc("/member/kick", {"project_id": pid, "user_id": self._s["user_id"], "target": target})

    # ---------- sürümler ----------
    def list_versions(self):
        try:
            with open(os.path.join(self._engine, "versions.json"), "r", encoding="utf-8") as f:
                vs = json.load(f)
        except Exception:
            vs = [{"version": ENGINE_VERSION, "date": "", "notes": "", "available": True}]
        for v in vs:
            v["current"] = v["version"] == ENGINE_VERSION
        return vs

    def install_version(self, version, folder):
        if version != ENGINE_VERSION:
            return {"error": "Bu sürüm henüz indirilebilir değil"}
        if not folder:
            return {"error": "Klasör seçmelisin"}
        try:
            dst = os.path.join(folder, "Lumen Engine %s" % version)
            ign = shutil.ignore_patterns("__pycache__", "*.pyc")
            shutil.copytree(self._engine, os.path.join(dst, "engine"), ignore=ign, dirs_exist_ok=True)
            if os.path.isdir(self._tools):
                shutil.copytree(self._tools, os.path.join(dst, "tools"), dirs_exist_ok=True)
            py = os.path.join(self._root, "runtime", "venv", "Scripts", "Lumen Engine.exe")
            if not os.path.exists(py):
                py = os.path.join(self._root, "runtime", "venv", "Scripts", "pythonw.exe")
            if not os.path.exists(py):
                py = sys.executable
            with open(os.path.join(dst, "Lumen Engine.bat"), "w", encoding="utf-8") as f:
                f.write('@echo off\r\nstart "" "%s" "%%~dp0engine\\main.py"\r\n' % py)
            return {"ok": True, "path": dst}
        except Exception as ex:
            return {"error": "İndirme başarısız: %s" % ex}

    # ---------- build ----------
    def build(self, pid, data):
        e = self._entry(pid)
        if not e:
            return {"error": "Proje bulunamadı"}
        log, errs = [], 0

        def L(t, k="info"):
            log.append({"t": t, "k": k})

        try:
            L("Build başlıyor: %s" % data["name"])
            path = e["path"]
            out = os.path.join(path, "Build")
            shutil.rmtree(out, ignore_errors=True)
            os.makedirs(os.path.join(out, "scripts"))
            self._write(e, data)
            sdir = os.path.join(path, "scripts")
            py = [s for s in data.get("scripts", []) if s["lang"] == "py"]
            cs = [s for s in data.get("scripts", []) if s["lang"] == "cs"]
            for s in py:
                fn = safe(s["name"], "script.py")
                try:
                    py_compile.compile(os.path.join(sdir, fn), cfile=os.path.join(out, "scripts", fn + "c"), doraise=True)
                    L("Python OK: %s" % fn, "ok")
                except py_compile.PyCompileError as ex:
                    ev = ex.exc_value
                    L("%s(%s): error PY: %s" % (fn, getattr(ev, "lineno", "?"), getattr(ev, "msg", str(ex))), "error")
                    errs += 1
            if cs:
                exe = os.path.join(self._tools, "LumenBuild.exe")
                if not os.path.exists(exe):
                    L("LumenBuild.exe bulunamadı (kurulumu tamamla). C# atlandı.", "warn")
                else:
                    r = subprocess.run([exe, sdir, os.path.join(out, "Game.dll")], capture_output=True, text=True,
                                       creationflags=NOWIN, timeout=180, encoding="utf-8", errors="replace")
                    for ln in (r.stdout + r.stderr).splitlines():
                        if not ln.strip():
                            continue
                        k = "error" if ": error" in ln else "warn" if ": warning" in ln else "info"
                        errs += 1 if k == "error" else 0
                        L(ln, k)
                    if r.returncode == 0:
                        L("C# OK: Game.dll", "ok")
            with open(os.path.join(self._engine, "ui", "runtime.js"), "r", encoding="utf-8") as f:
                rt = f.read()
            scene = json.dumps(data["scenes"][0], ensure_ascii=False).replace("</", "<\\/")
            html = ('<!doctype html><meta charset="utf-8"><title>%s</title>'
                    '<style>html,body{margin:0;height:100%%;background:#07070a;overflow:hidden}canvas{display:block}</style>'
                    '<canvas id="c"></canvas><script>%s</script><script>const SCENE=%s;const c=document.getElementById("c");'
                    'const dpr=window.devicePixelRatio||1;function fit(){c.width=innerWidth*dpr;c.height=innerHeight*dpr;'
                    'c.style.width=innerWidth+"px";c.style.height=innerHeight+"px"}fit();addEventListener("resize",fit);'
                    'LumenRuntime.start(c,SCENE,{dpr:dpr,game:true});</script>') % (
                data["name"].replace("<", ""), rt, scene)
            with open(os.path.join(out, "game.html"), "w", encoding="utf-8") as f:
                f.write(html)
            with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump({"name": data["name"], "engine": ENGINE_VERSION, "built": time.time(),
                           "python_scripts": len(py), "csharp_scripts": len(cs)}, f, indent=1)
            if errs == 0:
                L("Build başarılı → Build/game.html", "ok")
            else:
                L("Build %d hata ile tamamlandı" % errs, "error")
        except Exception as ex:
            errs += 1
            L("Build çöktü: %s" % ex, "error")
        try:
            self._cloud_save(pid, e.get("name", ""), data)
            self._audit("project_build", pid, e.get("name", ""))
        except Exception:
            pass
        return {"ok": errs == 0, "log": log, "out": os.path.join(e["path"], "Build")}
