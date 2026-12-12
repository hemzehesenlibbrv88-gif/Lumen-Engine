import os
import shutil
import sys
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "payload" / "engine"))
from backend import Api
import relay


class AdminBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.temp_dir.name) / "relay_data.json")
        relay.DB = {
            "projects": {},
            "users": {},
            "sessions": {},
            "events": [],
            "account_projects": {},
            "updates": [],
        }
        relay.FAILED = {}
        relay.INITIAL_ADMIN_PASSWORD = None

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_new_install_generates_one_time_password_and_forces_change(self):
        relay.init(self.db_path)

        password = relay.take_initial_admin_password()
        self.assertTrue(password)
        self.assertIsNone(relay.take_initial_admin_password())
        admin = next(iter(relay.DB["users"].values()))
        self.assertEqual(admin["username"], "admin")
        self.assertTrue(admin["must_change_password"])
        self.assertTrue(relay._check_secret(password, admin["password_salt"], admin["password_hash"]))

        login = relay.h_login({"identifier": "admin", "password": password})
        token = login["token"]
        self.assertTrue(login["user"]["must_change_password"])
        self.assertIsNone(relay._require_user({"session_token": token})[0])
        self.assertTrue(relay.h_me({"session_token": token})["ok"])

        changed = relay.h_change_password({
            "session_token": token,
            "current_password": password,
            "new_password": "chosen-by-owner",
        })
        self.assertTrue(changed["ok"])
        self.assertFalse(changed["user"]["must_change_password"])
        self.assertIsNotNone(relay._require_user({"session_token": token})[0])

    def test_pending_admin_password_rotates_on_restart(self):
        old_password = "old-temporary-value"
        salt, digest = relay._hash_secret(old_password)
        relay.DB["users"]["admin-id"] = {
            "id": "admin-id",
            "username": "legacy-admin",
            "email": "",
            "password_salt": salt,
            "password_hash": digest,
            "is_admin": True,
            "is_disabled": False,
            "must_change_password": True,
            "login_count": 0,
            "failed_login_count": 0,
            "projects_count": 0,
        }
        relay.init(self.db_path)
        first_password = relay.take_initial_admin_password()
        self.assertTrue(first_password)

        relay.init(self.db_path)
        second_password = relay.take_initial_admin_password()
        self.assertTrue(second_password)
        self.assertNotEqual(first_password, second_password)
        self.assertTrue(relay.h_login({"identifier": "admin", "password": second_password})["ok"])
        self.assertIn("error", relay.h_login({"identifier": "admin", "password": first_password}))

    def test_changed_admin_is_not_rotated(self):
        password = "owner-selected-password"
        salt, digest = relay._hash_secret(password)
        relay.DB["users"]["admin-id"] = {
            "id": "admin-id",
            "username": "admin",
            "email": "owner@gmail.com",
            "password_salt": salt,
            "password_hash": digest,
            "is_admin": True,
            "is_disabled": False,
            "must_change_password": False,
            "login_count": 1,
            "failed_login_count": 0,
            "projects_count": 0,
        }
        relay.init(self.db_path)

        self.assertIsNone(relay.take_initial_admin_password())
        self.assertTrue(relay.h_login({"identifier": "admin", "password": password})["ok"])

    def test_app_boot_uses_one_time_password_and_enforces_setup(self):
        relay.init(self.db_path)
        server = relay.make_server(0, host="127.0.0.1")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            api = Api.__new__(Api)
            api._s = {
                "user_id": "local-user",
                "user_name": "Lumen",
                "relay": f"http://127.0.0.1:{server.server_address[1]}",
                "legacy_migrated": True,
            }
            api._opener = build_opener(ProxyHandler({}))
            api._sync_offline = False
            api._srv = server
            api._jsave = lambda name, data: None
            api._ips = lambda: []

            boot = api.boot()

            self.assertTrue(boot["authenticated"])
            self.assertTrue(boot["user"]["must_change_password"])
            self.assertTrue(boot["first_run_password"])
            self.assertIsNone(relay.peek_initial_admin_password())
            self.assertNotIn("password", api._s)
        finally:
            server.shutdown()
            server.server_close()

    @unittest.skipUnless(sys.platform == "win32", "Windows interpreter branding test")
    def test_renamed_pythonw_runs_with_lumen_process_name(self):
        venv = Path(self.temp_dir.name) / "runtime"
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        scripts = venv / "Scripts"
        renamed_pythonw = scripts / "Lumen Engine.exe"
        shutil.copy2(scripts / "pythonw.exe", renamed_pythonw)

        result = subprocess.run(
            [str(renamed_pythonw), "-c", "import sys; sys.exit(0)"],
            cwd=self.temp_dir.name,
            timeout=30,
        )

        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
