# -*- coding: utf-8 -*-
"""Lumen Relay: hesaplar, oturumlar, denetim kaydı ve proje paylaşımı.

Not: Varsayılan sunucu yerel ağ içindir. İnternet üzerinden kullanırken HTTPS
(reverse proxy/VPN) kullanın; bu dosya tek başına TLS sağlamaz.
"""
import hashlib
import hmac
import json
import os
import random
import re
import secrets
import shutil
import sys
import threading
import time
import uuid
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 47800
ALL = ["view", "edit", "script", "manage"]
ROLES = {
    "owner": list(ALL),
    "admin": list(ALL),
    "editor": ["view", "edit", "script"],
    "viewer": ["view"],
}
HASH_ROUNDS = 240000
SESSION_DAYS = 30
MAX_EVENTS = 5000
LOCK = threading.RLock()
DB = {"projects": {}, "users": {}, "sessions": {}, "events": [], "account_projects": {}, "updates": []}
CODES = {}
DB_PATH = None
PACKAGE_DIR = None
FAILED = {}
INITIAL_ADMIN_PASSWORD = None


def _hash_secret(value, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", str(value).encode("utf-8"), bytes.fromhex(salt), HASH_ROUNDS)
    return salt, digest.hex()


def _check_secret(value, salt, digest):
    if not salt or not digest:
        return False
    _, check = _hash_secret(value, salt)
    return hmac.compare_digest(check, digest)


def _now():
    return time.time()


def _safe_text(v, limit=160):
    return str(v or "").strip().replace("\x00", "")[:limit]


def _email(v):
    return _safe_text(v, 254).lower()


def _full_name(u):
    return (u.get("first_name", "") + " " + u.get("last_name", "")).strip()


def _public_user(u):
    return {
        "id": u.get("id", ""),
        "username": u.get("username", ""),
        "first_name": u.get("first_name", ""),
        "last_name": u.get("last_name", ""),
        "full_name": _full_name(u),
        "email": u.get("email", ""),
        "is_admin": bool(u.get("is_admin")),
        "is_disabled": bool(u.get("is_disabled")),
        "created_at": u.get("created_at", 0),
        "last_login": u.get("last_login", 0),
        "login_count": int(u.get("login_count", 0)),
        "failed_login_count": int(u.get("failed_login_count", 0)),
        "projects_count": int(u.get("projects_count", 0)),
        "must_change_password": bool(u.get("must_change_password")),
        "recovery_configured": bool(u.get("dob_hash") and u.get("surname_hash")),
    }


def _mask_identifier(value):
    value = _safe_text(value, 254)
    if "@" in value:
        left, _, domain = value.partition("@")
        return (left[:2] + "***@" + domain) if left else "***@" + domain
    return value[:2] + "***" if len(value) > 2 else "***"


def _event(kind, actor_id="", target_user_id="", details=None, ok=None):
    row = {
        "id": uuid.uuid4().hex[:12],
        "time": _now(),
        "type": _safe_text(kind, 48),
        "actor_id": _safe_text(actor_id, 64),
        "target_user_id": _safe_text(target_user_id, 64),
        "ok": ok,
        "details": details if isinstance(details, dict) else {},
    }
    # Denetim kayıtlarında parola, oturum anahtarı veya ham kurtarma bilgisi tutulmaz.
    DB.setdefault("events", []).append(row)
    if len(DB["events"]) > MAX_EVENTS:
        del DB["events"][:-MAX_EVENTS]
    return row


def _rate_check(key, limit=5, window=600):
    t = _now()
    rows = [x for x in FAILED.get(key, []) if t - x < window]
    FAILED[key] = rows
    return len(rows) < limit


def _rate_fail(key):
    FAILED.setdefault(key, []).append(_now())


def _find_user(identifier):
    needle = _safe_text(identifier, 254).casefold()
    if not needle:
        return None, "missing"
    users = list(DB.get("users", {}).values())
    for u in users:
        if u.get("email", "").casefold() == needle or u.get("username", "").casefold() == needle:
            return u, None
    matches = [u for u in users if _full_name(u).casefold() == needle]
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        return None, "ambiguous"
    matches = [u for u in users if u.get("first_name", "").casefold() == needle]
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        return None, "ambiguous"
    return None, "missing"


def _issue_session(u):
    token = secrets.token_urlsafe(36)
    DB.setdefault("sessions", {})[token] = {
        "user_id": u["id"],
        "expires_at": _now() + SESSION_DAYS * 86400,
        "created_at": _now(),
    }
    u["last_login"] = _now()
    u["login_count"] = int(u.get("login_count", 0)) + 1
    _event("login_success", actor_id=u["id"], target_user_id=u["id"], details={"method": "password"}, ok=True)
    persist()
    return token


def _session_user(d):
    token = str(d.get("session_token") or "")
    rec = DB.setdefault("sessions", {}).get(token)
    if not rec:
        return None
    if rec.get("expires_at", 0) < _now():
        DB["sessions"].pop(token, None)
        return None
    return DB.get("users", {}).get(rec.get("user_id"))


def _require_user(d, allow_password_setup=False):
    u = _session_user(d)
    if not u:
        return None, {"error": "Oturum geçersiz veya süresi dolmuş. Yeniden giriş yap."}
    if u.get("must_change_password") and not allow_password_setup:
        return None, {"error": "Devam etmeden önce yönetici şifresini değiştir."}
    return u, None


def _require_admin(d):
    u, err = _require_user(d)
    if err:
        return None, err
    if not u.get("is_admin"):
        return None, {"error": "Bu bölüme yalnızca yönetici erişebilir."}
    return u, None


def init(path=None):
    global DB_PATH, PACKAGE_DIR, INITIAL_ADMIN_PASSWORD
    INITIAL_ADMIN_PASSWORD = None
    DB_PATH = path
    if path:
        PACKAGE_DIR = os.path.join(os.path.dirname(path), "update_packages")
        os.makedirs(PACKAGE_DIR, exist_ok=True)
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                DB.update(loaded)
        except Exception:
            # Bozuk dosya kaybolmasın; sonraki persist temiz bir DB yazar.
            try:
                os.replace(path, path + ".corrupt-" + time.strftime("%Y%m%d-%H%M%S"))
            except OSError:
                pass
    for k, default in (("projects", {}), ("users", {}), ("sessions", {}), ("events", []), ("account_projects", {}), ("updates", [])):
        if not isinstance(DB.get(k), type(default)):
            DB[k] = default
    seed_admin()
    persist()


def seed_admin():
    global INITIAL_ADMIN_PASSWORD
    users = DB.setdefault("users", {})
    existing = next((u for u in users.values() if u.get("is_admin")), None)
    if existing:
        existing.setdefault("username", "admin")
        existing.setdefault("first_name", "Lumen")
        existing.setdefault("last_name", "Anon")
        existing.setdefault("is_admin", True)
        existing.setdefault("login_count", 0)
        existing.setdefault("failed_login_count", 0)
        existing.setdefault("projects_count", 0)
        existing.setdefault("must_change_password", False)
        existing.setdefault("is_disabled", False)
        if existing.get("admin_setup_pending") or (
            existing.get("must_change_password") and not existing.get("email")
        ):
            _start_admin_setup(existing)
        return
    uid = uuid.uuid4().hex
    admin = {
        "id": uid, "username": "admin", "first_name": "Lumen", "last_name": "Admin",
        "email": "", "dob_salt": "", "dob_hash": "", "surname_salt": "", "surname_hash": "",
        "is_admin": True, "is_disabled": False, "created_at": _now(), "last_login": 0, "login_count": 0,
        "failed_login_count": 0, "projects_count": 0, "must_change_password": True,
        "admin_setup_pending": True,
    }
    users[uid] = admin
    _start_admin_setup(admin)


def _start_admin_setup(admin):
    global INITIAL_ADMIN_PASSWORD
    password = secrets.token_urlsafe(24)
    salt, digest = _hash_secret(password)
    admin["username"] = "admin"
    admin["password_salt"], admin["password_hash"] = salt, digest
    admin["must_change_password"] = True
    admin["admin_setup_pending"] = True
    for token, session in list(DB.setdefault("sessions", {}).items()):
        if session.get("user_id") == admin.get("id"):
            del DB["sessions"][token]
    INITIAL_ADMIN_PASSWORD = password


def take_initial_admin_password():
    global INITIAL_ADMIN_PASSWORD
    password = INITIAL_ADMIN_PASSWORD
    INITIAL_ADMIN_PASSWORD = None
    return password


def peek_initial_admin_password():
    return INITIAL_ADMIN_PASSWORD


def persist():
    if not DB_PATH:
        return
    try:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        tmp = DB_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(DB, f, ensure_ascii=False, indent=1)
        os.replace(tmp, DB_PATH)
    except Exception:
        # Bir kayıt diske yazılamadıysa sunucu çökmesin; hata loglanır.
        try:
            with open(DB_PATH + ".error.log", "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " persist başarısız\n")
        except Exception:
            pass


# ---------------- hesap ve oturum uçları ----------------
def h_register(d):
    email = _email(d.get("email"))
    first = _safe_text(d.get("first_name"), 60)
    last = _safe_text(d.get("last_name"), 60)
    dob = _safe_text(d.get("dob"), 10)
    password = str(d.get("password") or "")
    if not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@gmail\.com", email):
        return {"error": "Geçerli bir @gmail.com adresi yaz."}
    if len(first) < 2 or len(last) < 2:
        return {"error": "Ad ve soyad en az 2 karakter olmalı."}
    try:
        birth = date.fromisoformat(dob)
        if birth > date.today():
            return {"error": "Doğum tarihi gelecekte olamaz."}
    except Exception:
        return {"error": "Doğum tarihini YYYY-AA-GG biçiminde seç."}
    if len(password) < 8:
        return {"error": "Şifre en az 8 karakter olmalı."}
    if any(u.get("email") == email for u in DB["users"].values()):
        return {"error": "Bu Gmail adresiyle zaten hesap açılmış."}
    if not _rate_check("register:" + email, 4, 3600):
        return {"error": "Çok fazla kayıt denemesi. Daha sonra tekrar dene."}
    ps, ph = _hash_secret(password)
    ds, dh = _hash_secret(dob)
    ss, sh = _hash_secret(last.casefold())
    uid = uuid.uuid4().hex
    u = {
        "id": uid, "username": "", "first_name": first, "last_name": last, "email": email,
        "password_salt": ps, "password_hash": ph, "dob_salt": ds, "dob_hash": dh,
        "surname_salt": ss, "surname_hash": sh, "is_admin": False,
        "created_at": _now(), "last_login": 0, "login_count": 0, "failed_login_count": 0,
        "projects_count": 0, "must_change_password": False, "is_disabled": False,
    }
    DB["users"][uid] = u
    token = _issue_session(u)
    _event("account_created", actor_id=uid, target_user_id=uid,
           details={"email": _mask_identifier(email), "name": _full_name(u)}, ok=True)
    persist()
    return {"ok": True, "token": token, "user": _public_user(u)}


def h_login(d):
    identifier = _safe_text(d.get("identifier"), 254)
    password = str(d.get("password") or "")
    key = "login:" + identifier.casefold()
    if not _rate_check(key, 5, 600):
        _event("login_blocked", details={"identifier": _mask_identifier(identifier)}, ok=False)
        persist()
        return {"error": "Çok fazla hatalı deneme. 10 dakika sonra tekrar dene."}
    u, why = _find_user(identifier)
    if not u or not _check_secret(password, u.get("password_salt"), u.get("password_hash")):
        if u:
            u["failed_login_count"] = int(u.get("failed_login_count", 0)) + 1
        _rate_fail(key)
        _event("login_failed", actor_id="", target_user_id=u["id"] if u else "",
               details={"identifier": _mask_identifier(identifier), "reason": "wrong_credentials" if u else why},
               ok=False)
        persist()
        return {"error": "Ad/Gmail veya şifre hatalı."}
    if u.get("is_disabled"):
        _event("login_disabled_account", target_user_id=u["id"], details={"identifier": _mask_identifier(identifier)}, ok=False)
        persist()
        return {"error": "Bu hesap yönetici tarafından devre dışı bırakıldı."}
    token = _issue_session(u)
    persist()
    return {"ok": True, "token": token, "user": _public_user(u)}


def h_migrate_legacy(d):
    u, err = _require_user(d)
    if err:
        return err
    legacy = _safe_text(d.get("legacy_user_id"), 64)
    if not legacy or legacy == u["id"]:
        return {"ok": True, "migrated": 0}
    moved = 0
    for p in DB.get("projects", {}).values():
        members = p.get("members", {})
        old_member = members.pop(legacy, None)
        if old_member:
            if u["id"] not in members:
                old_member["name"] = _full_name(u)
                members[u["id"]] = old_member
            if p.get("owner") == legacy:
                p["owner"] = u["id"]
            moved += 1
    _event("legacy_data_migrated", actor_id=u["id"], target_user_id=u["id"],
           details={"shared_projects_migrated": moved}, ok=True)
    persist()
    return {"ok": True, "migrated": moved}


def h_me(d):
    u, err = _require_user(d, allow_password_setup=True)
    if err:
        return err
    return {"ok": True, "user": _public_user(u)}


def h_logout(d):
    u = _session_user(d)
    token = str(d.get("session_token") or "")
    if token:
        DB.setdefault("sessions", {}).pop(token, None)
    if u:
        _event("logout", actor_id=u["id"], target_user_id=u["id"], details={}, ok=True)
    persist()
    return {"ok": True}


def h_recover(d):
    identifier = _safe_text(d.get("identifier"), 254)
    dob = _safe_text(d.get("dob"), 10)
    surname = _safe_text(d.get("last_name"), 60).casefold()
    new_password = str(d.get("new_password") or "")
    key = "recover:" + identifier.casefold()
    if not _rate_check(key, 3, 900):
        _event("recovery_blocked", details={"identifier": _mask_identifier(identifier)}, ok=False)
        persist()
        return {"error": "Çok fazla kurtarma denemesi. 15 dakika sonra tekrar dene."}
    u, _ = _find_user(identifier)
    # Yönetici hesabı için herkese açık olabilecek bilgilerle parola sıfırlanamaz.
    valid = bool(u and not u.get("is_admin")
                 and _check_secret(dob, u.get("dob_salt"), u.get("dob_hash"))
                 and _check_secret(surname, u.get("surname_salt"), u.get("surname_hash")))
    if not valid or len(new_password) < 8:
        _rate_fail(key)
        _event("password_recovery_failed", actor_id="", target_user_id=u["id"] if u else "",
               details={"identifier": _mask_identifier(identifier)}, ok=False)
        persist()
        return {"error": "Hesap kurtarılamadı. Bilgileri kontrol et; yönetici hesabı bu yöntemle kurtarılamaz."}
    ps, ph = _hash_secret(new_password)
    u["password_salt"], u["password_hash"] = ps, ph
    for token, rec in list(DB.get("sessions", {}).items()):
        if rec.get("user_id") == u["id"]:
            del DB["sessions"][token]
    _event("password_recovered", actor_id=u["id"], target_user_id=u["id"], details={}, ok=True)
    persist()
    return {"ok": True, "message": "Şifre yenilendi. Yeni şifrenle giriş yap."}


def h_change_password(d):
    u, err = _require_user(d, allow_password_setup=True)
    if err:
        return err
    current = str(d.get("current_password") or "")
    new = str(d.get("new_password") or "")
    if not _check_secret(current, u.get("password_salt"), u.get("password_hash")):
        return {"error": "Mevcut şifre hatalı."}
    if len(new) < 8:
        return {"error": "Yeni şifre en az 8 karakter olmalı."}
    ps, ph = _hash_secret(new)
    u["password_salt"], u["password_hash"] = ps, ph
    u["must_change_password"] = False
    u.pop("admin_setup_pending", None)
    _event("password_changed", actor_id=u["id"], target_user_id=u["id"], details={}, ok=True)
    persist()
    return {"ok": True, "user": _public_user(u)}


def h_audit(d):
    u, err = _require_user(d)
    if err:
        return err
    action = _safe_text(d.get("action"), 48)
    allowed = {
        "project_create", "project_open", "project_save", "project_delete",
        "project_build", "project_share_send", "project_share_receive",
    }
    if action not in allowed:
        return {"error": "Geçersiz kayıt türü."}
    pid = _safe_text(d.get("project_id"), 64)
    name = _safe_text(d.get("project_name"), 80)
    details = {"project_id": pid, "project_name": name}
    _event(action, actor_id=u["id"], target_user_id=u["id"], details=details, ok=True)
    if pid:
        projects = DB.setdefault("account_projects", {})
        key = u["id"] + ":" + pid
        rec = projects.get(key, {"project_id": pid, "user_id": u["id"], "name": name, "created_at": _now()})
        if name:
            rec["name"] = name
        rec["last_action"] = action
        rec["modified_at"] = _now()
        if action == "project_create":
            rec["created_at"] = _now()
        if action == "project_delete":
            projects.pop(key, None)
        else:
            projects[key] = rec
    u["projects_count"] = len([p for p in DB.get("account_projects", {}).values() if p.get("user_id") == u["id"]])
    persist()
    return {"ok": True}


def h_cloud_save(d):
    u, err = _require_user(d)
    if err:
        return err
    pid = _safe_text(d.get("project_id"), 64)
    name = _safe_text(d.get("project_name"), 80) or "Adsız proje"
    data = d.get("data")
    if not pid or not isinstance(data, dict):
        return {"error": "Proje verisi geçersiz."}
    try:
        packed = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        size = len(packed.encode("utf-8"))
    except Exception:
        return {"error": "Proje verisi JSON biçiminde değil."}
    if size > 5 * 1024 * 1024:
        return {"error": "Bulut yedekleme sınırı 5 MB. Proje yerel olarak kaydedildi."}
    key = u["id"] + ":" + pid
    projects = DB.setdefault("account_projects", {})
    old = projects.get(key, {})
    projects[key] = {
        "project_id": pid, "user_id": u["id"], "name": name,
        "created_at": old.get("created_at", _now()), "modified_at": _now(),
        "last_action": "project_save", "data_size": size, "data": data,
    }
    u["projects_count"] = len([p for p in projects.values() if p.get("user_id") == u["id"]])
    persist()
    return {"ok": True, "size": size}


def h_admin_project_data(d):
    admin, err = _require_admin(d)
    if err:
        return err
    uid = _safe_text(d.get("user_id"), 64)
    pid = _safe_text(d.get("project_id"), 64)
    p = DB.get("account_projects", {}).get(uid + ":" + pid)
    if not p:
        return {"error": "Sunucuda proje verisi bulunamadı."}
    return {
        "ok": True, "project": {
            "project_id": pid, "name": p.get("name", ""), "data_size": p.get("data_size", 0),
            "modified_at": p.get("modified_at", 0), "data": p.get("data", {}),
        }
    }


def h_admin_user_action(d):
    admin, err = _require_admin(d)
    if err:
        return err
    uid = _safe_text(d.get("user_id"), 64)
    action = _safe_text(d.get("action"), 32)
    target = DB.get("users", {}).get(uid)
    if not target:
        return {"error": "Hesap bulunamadı."}
    if action == "set_admin":
        make_admin = bool(d.get("value"))
        if uid == admin.get("id") and not make_admin:
            return {"error": "Kendi yönetici yetkini buradan kaldıramazsın."}
        if not make_admin and target.get("is_admin"):
            admins = [x for x in DB.get("users", {}).values() if x.get("is_admin") and not x.get("is_disabled")]
            if len(admins) <= 1:
                return {"error": "Son yönetici hesabının yetkisi kaldırılamaz."}
        target["is_admin"] = make_admin
        _event("admin_role_changed", actor_id=admin["id"], target_user_id=uid, details={"is_admin": make_admin}, ok=True)
        persist()
        return {"ok": True, "user": _public_user(target)}
    if action == "set_disabled":
        disabled = bool(d.get("value"))
        if disabled and target.get("is_admin"):
            return {"error": "Yönetici hesapları bu panelden devre dışı bırakılamaz."}
        target["is_disabled"] = disabled
        if disabled:
            for token, rec in list(DB.get("sessions", {}).items()):
                if rec.get("user_id") == uid:
                    DB["sessions"].pop(token, None)
        _event("account_disabled" if disabled else "account_enabled", actor_id=admin["id"], target_user_id=uid, details={}, ok=True)
        persist()
        return {"ok": True, "user": _public_user(target)}
    if action == "update_profile":
        profile = d.get("value") if isinstance(d.get("value"), dict) else {}
        first = _safe_text(profile.get("first_name"), 60)
        last = _safe_text(profile.get("last_name"), 60)
        email = _email(profile.get("email"))
        dob = _safe_text(profile.get("dob"), 10)
        if len(first) < 2 or len(last) < 2:
            return {"error": "Ad ve soyad en az 2 karakter olmalı."}
        if not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@gmail\.com", email):
            return {"error": "Geçerli bir @gmail.com adresi yaz."}
        if any(x.get("id") != uid and x.get("email", "").casefold() == email for x in DB.get("users", {}).values()):
            return {"error": "Bu Gmail adresi başka bir hesapta kullanılıyor."}
        target_dob = dob
        if dob:
            try:
                birth = date.fromisoformat(dob)
                if birth > date.today():
                    return {"error": "Doğum tarihi gelecekte olamaz."}
            except Exception:
                return {"error": "Doğum tarihi YYYY-AA-GG biçiminde olmalı."}
        target["first_name"], target["last_name"], target["email"] = first, last, email
        ss, sh = _hash_secret(last.casefold())
        target["surname_salt"], target["surname_hash"] = ss, sh
        if target_dob:
            ds, dh = _hash_secret(target_dob)
            target["dob_salt"], target["dob_hash"] = ds, dh
        for token, rec in list(DB.get("sessions", {}).items()):
            if rec.get("user_id") == uid:
                DB["sessions"].pop(token, None)
        _event("admin_profile_updated", actor_id=admin["id"], target_user_id=uid,
               details={"email": _mask_identifier(email), "dob_reset": bool(target_dob)}, ok=True)
        persist()
        return {"ok": True, "user": _public_user(target)}
    if action == "revoke_sessions":
        count = 0
        for token, rec in list(DB.get("sessions", {}).items()):
            if rec.get("user_id") == uid:
                DB["sessions"].pop(token, None); count += 1
        _event("sessions_revoked", actor_id=admin["id"], target_user_id=uid, details={"count": count}, ok=True)
        persist()
        return {"ok": True, "revoked": count}
    if action == "reset_password":
        temporary = secrets.token_urlsafe(12)
        ps, ph = _hash_secret(temporary)
        target["password_salt"], target["password_hash"] = ps, ph
        target["must_change_password"] = True
        for token, rec in list(DB.get("sessions", {}).items()):
            if rec.get("user_id") == uid:
                DB["sessions"].pop(token, None)
        _event("admin_password_reset", actor_id=admin["id"], target_user_id=uid, details={}, ok=True)
        persist()
        return {"ok": True, "temporary_password": temporary}
    return {"error": "Bilinmeyen yönetici işlemi."}


def h_admin_overview(d):
    admin, err = _require_admin(d)
    if err:
        return err
    t = _now()
    events = DB.get("events", [])
    recent = [e for e in events if t - e.get("time", 0) <= 86400]
    return {
        "ok": True,
        "users": len(DB.get("users", {})),
        "logins_24h": sum(1 for e in recent if e.get("type") == "login_success"),
        "failed_24h": sum(1 for e in recent if e.get("type") in ("login_failed", "login_blocked")),
        "projects": len(DB.get("account_projects", {})),
        "active_sessions": sum(1 for s in DB.get("sessions", {}).values() if s.get("expires_at", 0) > t),
        "recent_events": list(reversed(events[-80:])),
        "users_list": [_public_user(u) for u in sorted(DB["users"].values(), key=lambda x: x.get("created_at", 0), reverse=True)],
    }


def h_admin_user(d):
    admin, err = _require_admin(d)
    if err:
        return err
    uid = _safe_text(d.get("user_id"), 64)
    u = DB.get("users", {}).get(uid)
    if not u:
        return {"error": "Hesap bulunamadı."}
    projects = [{k: v for k, v in p.items() if k != "data"}
                for p in DB.get("account_projects", {}).values() if p.get("user_id") == uid]
    events = [e for e in DB.get("events", []) if e.get("actor_id") == uid or e.get("target_user_id") == uid]
    return {
        "ok": True,
        "user": _public_user(u),
        "projects": sorted(projects, key=lambda x: x.get("modified_at", 0), reverse=True),
        "events": list(reversed(events[-250:])),
    }


# ---------------- paylaşım ve eşzamanlama ----------------
def perms_of(p, uid):
    m = p["members"].get(uid)
    if not m:
        return []
    return list(ALL) if m["role"] == "owner" else list(m.get("perms", []))


def norm_perms(role, perms):
    if role in ROLES:
        return list(ROLES[role])
    out = [x for x in (perms or []) if x in ALL]
    if "view" not in out:
        out.insert(0, "view")
    return out


def member_view(m, uid):
    t = _now()
    la = m.get("last_active")
    return {
        "uid": uid, "name": m["name"], "role": m["role"],
        "perms": list(ALL) if m["role"] == "owner" else m.get("perms", []),
        "online": t - m["last_seen"] < 12, "seen_ago": int(t - m["last_seen"]),
        "activity": m.get("activity", ""),
        "active_ago": None if not la else int(t - la),
    }


def h_ping(d):
    return {"ok": True, "name": "Lumen Relay", "accounts": True}


def h_code_new(d):
    u, err = _require_user(d)
    if err:
        return err
    t = _now()
    for k in [k for k, v in CODES.items() if v["exp"] < t]:
        del CODES[k]
    code = "%06d" % random.randint(0, 999999)
    for _ in range(100):
        if code not in CODES:
            break
        code = "%06d" % random.randint(0, 999999)
    CODES[code] = {"receiver": u["id"], "name": _full_name(u)[:40], "exp": t + 600, "result": None}
    return {"code": code, "ttl": 600}


def h_code_poll(d):
    u, err = _require_user(d)
    if err:
        return err
    c = CODES.get(str(d.get("code", "")))
    if not c or c["exp"] < _now():
        return {"status": "expired"}
    if c["receiver"] != u["id"]:
        return {"error": "Bu kod sana ait değil"}
    if c["result"]:
        res = c["result"]
        del CODES[str(d["code"])]
        return dict(res, status="ready")
    return {"status": "waiting", "left": int(c["exp"] - _now())}


def h_code_send(d):
    sender_user, err = _require_user(d)
    if err:
        return err
    code = str(d.get("code", "")).strip()
    c = CODES.get(code)
    if not c or c["exp"] < _now() or c["result"]:
        return {"error": "Kod geçersiz veya süresi dolmuş"}
    sender, pid = sender_user["id"], _safe_text(d.get("project_id"), 64)
    role = d.get("role", "editor")
    if role not in ("admin", "editor", "viewer", "custom"):
        role = "editor"
    perms = norm_perms(role, d.get("perms"))
    p = DB["projects"].get(pid)
    if not p:
        p = DB["projects"][pid] = {
            "title": d.get("title", "Proje"), "owner": sender, "rev": 1, "data": d.get("data"),
            "members": {sender: {"name": _full_name(sender_user), "role": "owner", "perms": list(ALL),
                                 "last_seen": _now(), "last_active": _now(), "activity": ""}},
        }
    elif "manage" not in perms_of(p, sender):
        return {"error": "Bu projeyi paylaşma iznin yok"}
    if c["receiver"] == sender:
        return {"error": "Kendi kodunu kullanamazsın"}
    old = p["members"].get(c["receiver"])
    if old and old["role"] == "owner":
        return {"error": "Alıcı zaten proje sahibi"}
    receiver = DB["users"].get(c["receiver"])
    display = (d.get("member_name") or c.get("name") or "Üye")[:40]
    if receiver:
        display = _full_name(receiver)
    p["members"][c["receiver"]] = {
        "name": display, "role": role, "perms": perms, "last_seen": 0, "last_active": 0, "activity": "",
    }
    c["result"] = {"project_id": pid, "title": p["title"], "role": role, "perms": perms,
                   "owner_name": p["members"][p["owner"]]["name"]}
    _event("project_shared", actor_id=sender, target_user_id=c["receiver"],
           details={"project_id": pid, "project_name": _safe_text(d.get("title"), 80)}, ok=True)
    persist()
    return {"ok": True, "rev": p["rev"]}


def h_pull(d):
    u, err = _require_user(d)
    if err:
        return err
    p = DB["projects"].get(d.get("project_id"))
    uid = u["id"]
    if not p or uid not in p["members"]:
        return {"kicked": True}
    m = p["members"][uid]
    t = _now()
    m["last_seen"] = t
    m["activity"] = _safe_text(d.get("activity"), 120)
    if d.get("active"):
        m["last_active"] = t
    out = {"rev": p["rev"], "title": p["title"], "role": m["role"], "perms": perms_of(p, uid),
           "members": [member_view(v, k) for k, v in p["members"].items()]}
    if int(d.get("rev", -1)) != p["rev"]:
        out["data"] = p["data"]
    return out


def h_push(d):
    u, err = _require_user(d)
    if err:
        return err
    p = DB["projects"].get(d.get("project_id"))
    uid = u["id"]
    if not p or uid not in p["members"]:
        return {"error": "Bu projeye erişimin yok", "kicked": True}
    pm = perms_of(p, uid)
    if "edit" not in pm and "script" not in pm:
        return {"error": "Düzenleme iznin yok"}
    p["data"] = d.get("data")
    p["rev"] += 1
    m = p["members"][uid]
    m["last_active"] = m["last_seen"] = _now()
    persist()
    return {"ok": True, "rev": p["rev"]}


def _can_touch(p, caller, target):
    if "manage" not in perms_of(p, caller):
        return "Üye yönetme iznin yok"
    tm = p["members"].get(target)
    if not tm:
        return "Üye bulunamadı"
    if tm["role"] == "owner":
        return "Proje sahibine dokunulamaz"
    if p["members"][caller]["role"] != "owner" and tm["role"] == "admin":
        return "Yöneticiyi sadece sahip değiştirebilir"
    return None


def h_member_set(d):
    u, err = _require_user(d)
    if err:
        return err
    p = DB["projects"].get(d.get("project_id"))
    if not p:
        return {"error": "Proje yok"}
    caller = u["id"]
    err = _can_touch(p, caller, d.get("target"))
    if err:
        return {"error": err}
    tm = p["members"][d["target"]]
    if d.get("name"):
        tm["name"] = _safe_text(d["name"], 40)
    role = d.get("role")
    if role:
        if role not in ("admin", "editor", "viewer", "custom"):
            return {"error": "Geçersiz rütbe"}
        if role == "admin" and p["members"][caller]["role"] != "owner":
            return {"error": "Yönetici atamak için sahip olmalısın"}
        tm["role"] = role
        tm["perms"] = norm_perms(role, d.get("perms") if d.get("perms") is not None else tm.get("perms"))
    elif d.get("perms") is not None and tm["role"] == "custom":
        tm["perms"] = norm_perms("custom", d["perms"])
    persist()
    return {"ok": True}


def h_member_kick(d):
    u, err = _require_user(d)
    if err:
        return err
    p = DB["projects"].get(d.get("project_id"))
    if not p:
        return {"error": "Proje yok"}
    err = _can_touch(p, u["id"], d.get("target"))
    if err:
        return {"error": err}
    del p["members"][d["target"]]
    persist()
    return {"ok": True}


def h_leave(d):
    u, err = _require_user(d)
    if err:
        return err
    p = DB["projects"].get(d.get("project_id"))
    if p and u["id"] in p["members"] and p["members"][u["id"]]["role"] != "owner":
        del p["members"][u["id"]]
        persist()
    return {"ok": True}


# ---------------- paket güncelleme uçları ----------------
def _version_key(value):
    nums = re.findall(r"\d+", str(value or "0"))
    return tuple(int(x) for x in nums[:4]) or (0,)


def _update_package_path(package_id):
    if not PACKAGE_DIR or not re.fullmatch(r"[a-f0-9]{32}", str(package_id or "")):
        return None
    return os.path.join(PACKAGE_DIR, package_id + ".zip")


def h_admin_updates_list(d):
    admin, err = _require_admin(d)
    if err:
        return err
    rows = []
    for item in sorted(DB.get("updates", []), key=lambda x: x.get("created_at", 0), reverse=True):
        row = dict(item)
        row.pop("package_path", None)
        rows.append(row)
    return {"ok": True, "updates": rows}


def h_admin_update_publish(d):
    admin, err = _require_admin(d)
    if err:
        return err
    package_id = _safe_text(d.get("package_id"), 64)
    package_path = _update_package_path(package_id)
    if not package_path or not os.path.isfile(package_path):
        return {"error": "Yüklenen güncelleme paketi sunucuda bulunamadı."}
    version = _safe_text(d.get("version"), 24)
    title = _safe_text(d.get("title"), 90)
    notes = _safe_text(d.get("notes"), 1200)
    if not re.fullmatch(r"\d+(?:\.\d+){1,3}", version):
        return {"error": "Sürümü 0.3 veya 0.3.1 biçiminde yaz."}
    if not title:
        return {"error": "Güncelleme adı boş olamaz."}
    try:
        schedule_at = float(d.get("schedule_at") or 0)
    except (TypeError, ValueError):
        return {"error": "Yayın tarihi geçersiz."}
    size = os.path.getsize(package_path)
    if size < 50 or size > 200 * 1024 * 1024:
        return {"error": "Paket boyutu geçersiz (50 bayt–200 MB)."}
    row = {
        "id": package_id, "version": version, "title": title, "notes": notes,
        "size_bytes": size, "created_at": _now(), "schedule_at": schedule_at or _now(),
        "created_by": admin.get("id", ""), "status": "scheduled" if schedule_at > _now() else "published",
    }
    DB.setdefault("updates", []).append(row)
    _event("update_published", actor_id=admin["id"], details={"version": version, "title": title}, ok=True)
    persist()
    return {"ok": True, "update": row}


def h_admin_update_schedule(d):
    admin, err = _require_admin(d)
    if err:
        return err
    update_id = _safe_text(d.get("update_id"), 64)
    try:
        schedule_at = float(d.get("schedule_at") or 0)
    except (TypeError, ValueError):
        return {"error": "Tarih geçersiz."}
    for item in DB.get("updates", []):
        if item.get("id") == update_id and item.get("status") != "canceled":
            item["schedule_at"] = schedule_at or _now()
            item["status"] = "scheduled" if item["schedule_at"] > _now() else "published"
            _event("update_rescheduled", actor_id=admin["id"], details={"version": item.get("version"), "schedule_at": item["schedule_at"]}, ok=True)
            persist()
            return {"ok": True, "update": item}
    return {"error": "Güncelleme bulunamadı."}


def h_admin_update_cancel(d):
    admin, err = _require_admin(d)
    if err:
        return err
    update_id = _safe_text(d.get("update_id"), 64)
    for item in DB.get("updates", []):
        if item.get("id") == update_id:
            item["status"] = "canceled"
            _event("update_canceled", actor_id=admin["id"], details={"version": item.get("version")}, ok=True)
            persist()
            return {"ok": True}
    return {"error": "Güncelleme bulunamadı."}


def h_updates_check(d):
    u, err = _require_user(d)
    if err:
        return err
    current = _safe_text(d.get("current_version"), 24) or "0"
    candidates = [x for x in DB.get("updates", [])
                  if x.get("status") != "canceled" and float(x.get("schedule_at", 0)) <= _now()
                  and _version_key(x.get("version")) > _version_key(current)]
    if not candidates:
        return {"ok": True, "available": False}
    latest = sorted(candidates, key=lambda x: _version_key(x.get("version")), reverse=True)[0]
    return {"ok": True, "available": True, "update": {
        "id": latest["id"], "version": latest.get("version", ""), "title": latest.get("title", ""),
        "notes": latest.get("notes", ""), "size_bytes": latest.get("size_bytes", 0),
        "schedule_at": latest.get("schedule_at", 0), "created_at": latest.get("created_at", 0),
    }}


ROUTES = {
    "/ping": h_ping,
    "/account/register": h_register,
    "/account/login": h_login,
    "/account/me": h_me,
    "/account/logout": h_logout,
    "/account/migrate-legacy": h_migrate_legacy,
    "/account/recover": h_recover,
    "/account/change-password": h_change_password,
    "/audit": h_audit,
    "/project/cloud-save": h_cloud_save,
    "/admin/overview": h_admin_overview,
    "/admin/user": h_admin_user,
    "/admin/user-action": h_admin_user_action,
    "/admin/project-data": h_admin_project_data,
    "/admin/updates/list": h_admin_updates_list,
    "/admin/updates/publish": h_admin_update_publish,
    "/admin/updates/schedule": h_admin_update_schedule,
    "/admin/updates/cancel": h_admin_update_cancel,
    "/updates/check": h_updates_check,
    "/code/new": h_code_new,
    "/code/poll": h_code_poll,
    "/code/send": h_code_send,
    "/project/pull": h_pull,
    "/project/push": h_push,
    "/member/set": h_member_set,
    "/member/kick": h_member_kick,
    "/project/leave": h_leave,
}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        # CORS gerekli: WebView sayfası yerel dosyadan yüklenir.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self._send({"ok": True})

    def do_GET(self):
        if self.path == "/ping":
            return self._send({"ok": True, "name": "Lumen Relay", "accounts": True})
        if self.path.startswith("/updates/file/"):
            update_id = self.path.rsplit("/", 1)[-1]
            token = self.headers.get("X-Lumen-Session", "")
            with LOCK:
                user = _session_user({"session_token": token})
                row = next((x for x in DB.get("updates", []) if x.get("id") == update_id), None)
                if not user or not row or row.get("status") == "canceled" or float(row.get("schedule_at", 0)) > _now():
                    return self._send({"error": "Güncelleme paketi için yetki veya yayın bulunamadı."}, 403)
                path = _update_package_path(update_id)
                if not path or not os.path.isfile(path):
                    return self._send({"error": "Güncelleme paketi sunucuda bulunamadı."}, 404)
                size = os.path.getsize(path)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", 'attachment; filename="LumenUpdate-%s.zip"' % update_id)
            self.end_headers()
            try:
                with open(path, "rb") as src:
                    shutil.copyfileobj(src, self.wfile, length=1024 * 1024)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        self._send({"ok": True, "name": "Lumen Relay", "accounts": True})

    def do_PUT(self):
        parts = self.path.strip("/").split("/")
        if len(parts) != 3 or parts[:2] != ["admin", "update-package"]:
            return self._send({"error": "not found"}, 404)
        package_id = parts[2]
        path = _update_package_path(package_id)
        if not path:
            return self._send({"error": "Paket kimliği geçersiz."}, 400)
        token = self.headers.get("X-Lumen-Session", "")
        with LOCK:
            admin = _session_user({"session_token": token})
            if not admin or not admin.get("is_admin"):
                return self._send({"error": "Bu işlem için yönetici yetkisi gerekli."}, 403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n < 50 or n > 200 * 1024 * 1024:
                return self._send({"error": "Paket 50 bayt ile 200 MB arasında olmalı."}, 413)
            os.makedirs(PACKAGE_DIR, exist_ok=True)
            tmp = path + ".tmp"
            remaining = n
            with open(tmp, "wb") as dst:
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise IOError("Paket yüklemesi tamamlanmadı.")
                    dst.write(chunk)
                    remaining -= len(chunk)
            import zipfile
            with zipfile.ZipFile(tmp, "r") as zf:
                names = [x for x in zf.namelist() if not x.endswith("/")]
                valid = bool(names) and all(
                    (name.replace("\\", "/").split("/")[0] in ("engine", "tools", "assets")
                     and not name.startswith("/") and ".." not in name.replace("\\", "/").split("/"))
                    for name in names
                )
                if not valid:
                    raise ValueError("ZIP içinde yalnızca engine, tools ve assets klasörleri bulunmalı.")
                if not any(x.startswith("engine/") for x in names):
                    raise ValueError("ZIP içinde engine klasörü bulunamadı.")
                bad = zf.testzip()
                if bad:
                    raise ValueError("ZIP dosyası bozuk: " + bad)
            os.replace(tmp, path)
            return self._send({"ok": True, "size_bytes": n})
        except Exception as exc:
            try:
                if os.path.exists(tmp): os.remove(tmp)
            except Exception:
                pass
            return self._send({"error": "Paket yüklenemedi: %s" % _safe_text(exc, 180)}, 400)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n < 0 or n > 20 * 1024 * 1024:
                return self._send({"error": "İstek boyutu sınırı aşıldı."}, 413)
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict):
                return self._send({"error": "JSON nesnesi bekleniyordu."}, 400)
        except Exception:
            return self._send({"error": "Geçersiz JSON."}, 400)
        fn = ROUTES.get(self.path)
        if not fn:
            return self._send({"error": "not found"}, 404)
        try:
            with LOCK:
                r = fn(d)
                if not isinstance(r, dict):
                    r = {"error": "Sunucu geçersiz yanıt verdi."}
            self._send(r)
        except KeyError as e:
            self._send({"error": "Eksik alan: %s" % e}, 400)
        except Exception as e:
            self._send({"error": "Sunucu hatası: %s" % _safe_text(e, 180)}, 500)


def make_server(port=PORT, host="0.0.0.0"):
    return ThreadingHTTPServer((host, port), H)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else PORT
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    os.makedirs(os.path.join(base, "LumenEngine"), exist_ok=True)
    init(os.path.join(base, "LumenEngine", "relay_data.json"))
    print("Lumen Relay çalışıyor: port %d (kapatmak için Ctrl+C)" % port)
    initial_password = take_initial_admin_password()
    if initial_password:
        print("İlk yönetici: admin / %s (ilk girişte parolayı değiştirin)" % initial_password)
    make_server(port).serve_forever()
