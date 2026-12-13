import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import test_support  # isolated default application state
import fineops_runtime as runtime
import weekly_load_report as app


def valid_config():
    cfg = copy.deepcopy(app.DEFAULT_CONFIG)
    cfg.update(host="https://example.invalid", username="test-user", password="test-secret",
               autostart_enabled=True, boot_delay_min=0)
    return cfg


class ConfigurationTests(unittest.TestCase):
    def test_demo_process_redirects_all_application_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            code = """import weekly_load_report as core
from pathlib import Path
import sys
base = Path(sys.argv[-1]).resolve() / 'demo'
for path in (core.CONFIG_FILE, core.THRESH_FILE, core.PRESSURE_FILE, core.USERCNT_FILE,
             core.LOG_FILE, core.FEISHU_WEB_LEDGER):
    assert Path(path).parent == base, path
assert Path(core.data_dir()) == base
"""
            subprocess.run([sys.executable, "-B", "-c", code, "--demo", "--data-dir", str(root)],
                           check=True, timeout=30)
            self.assertEqual(list(root.iterdir()), [root / "demo"])

    def test_validation_rejects_unsafe_urls_bad_ranges_and_malformed_windows(self):
        invalid = [
            ("host", "file:///tmp/x"), ("host", "https://user:secret@example.invalid"),
            ("host", "https://example.invalid?token=secret"),
            ("host", "https://example.invalid:99999"), ("host", "https://example.invalid:abc"),
            ("conc_limit_bi", 0), ("conc_limit_bi", 1.5), ("conc_limit_bi", True),
            ("gc_percentile", float("nan")), ("gc_percentile", 0),
            ("cpu_window", "5m);drop"), ("morning_start", "7:00"),
            ("morning_start", "25:00"), ("morning_start", "11:00"),
            ("boot_delay_min", -1), ("atrust_wait", 301),
            ("request_timeout", float("nan")), ("request_timeout", 61),
            ("request_attempts", 0), ("request_attempts", 1.5),
        ]
        for key, value in invalid:
            with self.subTest(key=key, value=value), self.assertRaises((ValueError, TypeError)):
                runtime.validate_config({**valid_config(), key: value})
        self.assertIsNotNone(runtime.validate_config(valid_config()))

    def test_environment_wins_and_environment_secrets_never_persist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "CONFIG_FILE", str(Path(tmp) / "config.json")), \
                patch.dict(os.environ, {"FINOPS_HOST": "https://env.invalid", "FINOPS_USERNAME": "env-user",
                                        "FINOPS_PASSWORD": "env-password"}), patch.object(app, "log"):
            Path(app.CONFIG_FILE).write_text(json.dumps({"host": "https://file.invalid", "username": "file-user",
                                                       "password": "file-password"}), encoding="utf-8")
            cfg = app.load_config()
            self.assertEqual((cfg["host"], cfg["username"], cfg["password"]),
                             ("https://env.invalid", "env-user", "env-password"))
            cfg["remember_password"] = True
            self.assertTrue(app.save_config(cfg))
            text = Path(app.CONFIG_FILE).read_text(encoding="utf-8")
            self.assertNotIn("env-password", text)
            self.assertNotIn("file-password", text)
            self.assertNotIn("env-user", text)
            self.assertNotIn('"password"', text)

    def test_corrupt_config_is_reported_and_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "CONFIG_FILE", str(Path(tmp) / "config.json")), \
                patch.object(app, "log"):
            Path(app.CONFIG_FILE).write_text("{broken", encoding="utf-8")
            cfg = app.load_config()
            self.assertIn("_config_error", cfg)
            self.assertFalse(app.save_config(cfg))
            self.assertEqual(Path(app.CONFIG_FILE).read_text(encoding="utf-8"), "{broken")

    def test_atomic_json_failure_preserves_original_and_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            runtime.atomic_json(path, {"value": 1})
            with patch.object(runtime.os, "replace", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    runtime.atomic_json(path, {"value": 2})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"value": 1})
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])
            with self.assertRaises(ValueError):
                runtime.atomic_json(path, {"value": float("nan")})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"value": 1})


class SecretTests(unittest.TestCase):
    def test_log_redacts_known_values_structured_secrets_and_feishu_token(self):
        runtime.register_secret("registered-secret-value")
        message = ('username="alice" password=hello accessToken: "jwt123" Cookie: "session=abc; xyz=def" '
                   'Authorization: Bearer token123 registered-secret-value '
                   'https://tenant.feishu.cn/base/baseToken123?table=tblA&token=querySecret')
        redacted = runtime.redact(message)
        for secret in ("alice", "hello", "jwt123", "abc", "def", "token123", "registered-secret-value",
                       "baseToken123", "querySecret"):
            self.assertNotIn(secret, redacted)
        self.assertIn("table=tblA", redacted)
        self.assertIn("已脱敏", redacted)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI only")
    def test_windows_dpapi_roundtrip_and_corruption_fail(self):
        secret = "测试密码-Only-A-Test-123"
        protected = runtime.protect_secret(secret)
        self.assertNotEqual(protected, secret)
        self.assertEqual(runtime.unprotect_secret(protected), secret)
        self.assertNotIn(secret, protected)
        with self.assertRaises(Exception):
            runtime.unprotect_secret("bm90LWEtRFBBUEktYmxvYg==")


class TaskTests(unittest.TestCase):
    def test_file_lock_excludes_another_process_and_recovers_after_release(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"FINEOPS_DATA_DIR": tmp}):
            code = "from fineops_runtime import FileLock\nwith FileLock('task'): print('locked')"
            env = dict(os.environ)
            with runtime.FileLock("task"):
                result = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env, timeout=10)
                self.assertNotEqual(result.returncode, 0)
            result = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"locked", result.stdout)

    def test_cancel_duplicate_clicks_and_state_recovery(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"FINEOPS_DATA_DIR": tmp}):
            controller = runtime.TaskController()
            began = threading.Event()
            def task():
                began.set()
                runtime.interruptible_wait(5)
            self.assertTrue(controller.start("first", task))
            self.assertTrue(began.wait(2))
            self.assertFalse(controller.start("duplicate", lambda: None))
            controller.cancel()
            controller.thread.join(2)
            self.assertFalse(controller.thread.is_alive())
            event = controller.events.get(timeout=1)
            self.assertEqual(event[:2], ("cancelled", "first"))
            self.assertTrue(controller.busy)  # GUI consumes the terminal event before restoring buttons.
            controller.finish()
            self.assertFalse(controller.busy)
            self.assertTrue(controller.start("retry", lambda: 42))
            controller.thread.join(2)
            self.assertEqual(controller.events.get(timeout=1), ("done", "retry", 42))

    def test_worker_errors_are_redacted_and_end_as_error_event(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"FINEOPS_DATA_DIR": tmp}):
            controller = runtime.TaskController()
            def fail():
                raise RuntimeError("password=sensitive-password")
            controller.start("failure", fail)
            controller.thread.join(2)
            event = controller.events.get(timeout=1)
            self.assertEqual(event[:2], ("error", "failure"))
            self.assertNotIn("sensitive-password", " ".join(event[2]))
            controller.finish()
            self.assertFalse(controller.busy)

    def test_nested_cancel_scope_restores_outer_event(self):
        outer, inner = threading.Event(), threading.Event()
        with runtime.cancellation(outer):
            with runtime.cancellation(inner):
                inner.set()
                with self.assertRaises(runtime.TaskCancelled):
                    runtime.check_cancelled()
            runtime.check_cancelled()
            outer.set()
            with self.assertRaises(runtime.TaskCancelled):
                runtime.interruptible_wait(0)


class AutostartTests(unittest.TestCase):
    def test_invalid_window_and_delay_cancellation_stop_before_network(self):
        cfg = {**valid_config(), "morning_start": "broken"}
        with patch.object(app, "env_check") as check:
            with self.assertRaises(ValueError):
                app._do_autostart(cfg)
            check.assert_not_called()
        cfg = {**valid_config(), "boot_delay_min": 10}
        with patch.object(app, "env_check") as check, \
                patch.object(app, "interruptible_wait", side_effect=runtime.TaskCancelled("cancel")), patch.object(app, "log"):
            with self.assertRaises(runtime.TaskCancelled):
                app._do_autostart(cfg)
            check.assert_not_called()

    def test_silent_collection_uses_lock_network_only_and_no_extra_log_handle(self):
        cfg = valid_config()
        morning = int(app.report_timestamp(app.dt.datetime(2026, 12, 12, 8)))
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"FINEOPS_DATA_DIR": tmp}), \
                patch.object(app.time, "time", return_value=morning), patch.object(app, "log") as log, \
                patch.object(app, "env_check", return_value={"network": {"ok": True}}) as check, \
                patch.object(app, "FineOps") as client, patch.object(app, "collect_daily") as collect:
            app._do_autostart(cfg)
            check.assert_called_once_with(cfg, allow_atrust=True, popup_if_logged_out=False, need_feishu=False)
            collect.assert_called_once_with(client.return_value.login.return_value, cfg)
            self.assertTrue((Path(tmp) / "task.lock").is_file())
            # Existing log() handles persistence, rather than a second permanent run.log descriptor.
            with patch.object(app, "load_config", return_value=cfg), patch.object(app, "_do_autostart") as run:
                app.do_autostart_run()
                run.assert_called_once_with(cfg)
                self.assertNotIn("_file", log.__dict__)


if __name__ == "__main__":
    unittest.main()
