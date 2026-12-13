"""Real Tk task editor with mock browser and temporary state only."""
import os
import gc
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import test_support  # isolated default application state
import weekly_load_report as app
from fineops_runtime import FileLock, interruptible_wait


URL = "https://demo.feishu.cn/base/baseDemo?table=tblDemo&view=vewDemo"
SCHEMA = {"fields": {"文本": {"id": "fldText", "type": 1}}, "table_id": "tblDemo"}


class MockBrowser:
    attempts = 0
    mode = "success"
    entered = threading.Event()
    page_closed = 0

    def __init__(self, cfg):
        self.page = None

    def ensure_browser(self, url):
        type(self).attempts += 1
        type(self).entered.set()
        if self.mode == "wait":
            while True:
                interruptible_wait(0.01)
        if self.mode == "failure":
            raise TimeoutError("mock timeout")

    def connect(self, url):
        def close(_):
            MockBrowser.page_closed += 1
        self.page = type("Page", (), {"close": close})()

    def page_error(self):
        return "无权限" if self.mode == "permission" else ""

    def wait_params(self, **kwargs):
        return True

    def goto_table(self, task, **kwargs):
        return True

    def discover_schema(self, **kwargs):
        return SCHEMA


@unittest.skipUnless(app._TK_OK, "tkinter unavailable")
class TaskEditorTests(unittest.TestCase):
    def setUp(self):
        # Mock callbacks form Tk reference cycles; dispose them on their owner thread.
        gc.disable()
        self.addCleanup(lambda: (gc.collect(), gc.enable()))
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {"FINEOPS_DATA_DIR": self.temp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.root = app.tk.Tk()
        self.root.withdraw()
        self.editor = app.TaskEditor(self.root)
        self.editor.withdraw()
        self.editor.e_url.insert(0, URL)
        MockBrowser.mode = "success"
        MockBrowser.attempts = 0
        MockBrowser.page_closed = 0
        MockBrowser.entered = threading.Event()
        self.main_thread = threading.get_ident()
        real_config = self.editor.lbl.configure
        def checked_config(*args, **kwargs):
            self.assertEqual(threading.get_ident(), self.main_thread, "worker touched Tk")
            return real_config(*args, **kwargs)
        for p in (patch.object(app, "FeishuWeb", MockBrowser),
                  patch.object(app, "load_config", return_value={}),
                  patch.object(app, "close_feishu_browser"),
                  patch.object(app, "log"),
                  patch.object(app.messagebox, "showinfo"),
                  patch.object(app.messagebox, "askyesno", return_value=True),
                  patch.object(self.editor.lbl, "configure", checked_config)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.cleanup_windows)

    def cleanup_windows(self):
        if self.editor._parse_controller.busy:
            self.editor._parse_controller.cancel()
            self.editor._parse_controller.thread.join(2)
            self.editor._parse_controller.finish()
        if not self.editor._destroyed:
            self.editor.destroy()
        app.messagebox.cancel_widget_callbacks(self.root)
        self.root.destroy()

    def pump(self, predicate, timeout=3):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if predicate():
                return
            time.sleep(0.005)
        self.fail("Tk event loop did not reach expected state")

    def test_success_updates_main_thread_and_restores_controls(self):
        self.assertTrue(self.editor.parse_table())
        self.assertTrue(self.editor.parse_button.instate(["disabled"]))
        self.assertTrue(self.editor.save_button.instate(["disabled"]))
        self.pump(lambda: not self.editor._parse_controller.busy)
        self.assertEqual(self.editor.schema, SCHEMA)
        self.assertTrue(self.editor.parse_button.instate(["!disabled"]))
        self.assertTrue(self.editor.save_button.instate(["!disabled"]))
        self.assertEqual(MockBrowser.page_closed, 1)

    def test_duplicate_click_starts_one_worker_and_cancel_restores_state(self):
        MockBrowser.mode = "wait"
        self.assertTrue(self.editor.parse_table())
        self.assertFalse(self.editor.parse_table())
        self.assertTrue(MockBrowser.entered.wait(1))
        self.assertEqual(MockBrowser.attempts, 1)
        self.assertFalse(self.editor._parse_controller.thread.daemon)
        self.editor.save()
        self.assertIsNone(self.editor.result)
        self.editor._cancel_parse()
        self.pump(lambda: not self.editor._parse_controller.busy)
        self.assertIn("已取消", self.editor.lbl.cget("text"))
        self.assertFalse(self.editor._destroyed)
        self.assertTrue(self.editor.save_button.instate(["!disabled"]))

    def test_close_waits_for_cancelled_worker_before_destroy(self):
        MockBrowser.mode = "wait"
        self.editor.parse_table()
        self.assertTrue(MockBrowser.entered.wait(1))
        self.editor._request_close()
        self.assertFalse(self.editor._destroyed)
        self.pump(lambda: self.editor._destroyed)
        self.editor._parse_controller.thread.join(1)
        self.assertFalse(self.editor._parse_controller.thread.is_alive())
        self.assertIsNone(self.editor._parse_poll_id)

    def test_declining_close_keeps_running_task(self):
        MockBrowser.mode = "wait"
        self.editor.parse_table()
        self.assertTrue(MockBrowser.entered.wait(1))
        with patch.object(app.messagebox, "askyesno", return_value=False):
            self.editor._request_close()
        self.assertTrue(self.editor._parse_controller.busy)
        self.assertFalse(self.editor._parse_controller.cancel_event.is_set())
        self.editor._cancel_parse()
        self.pump(lambda: not self.editor._parse_controller.busy)

    def test_transient_failures_retry_three_times_and_restore(self):
        MockBrowser.mode = "failure"
        with patch.object(app, "interruptible_wait", side_effect=lambda _: app.check_cancelled()):
            self.editor.parse_table()
            self.pump(lambda: not self.editor._parse_controller.busy)
        self.assertEqual(MockBrowser.attempts, 3)
        self.assertIn("重试 3 次", self.editor.lbl.cget("text"))
        self.assertTrue(self.editor.parse_button.instate(["!disabled"]))

    def test_permission_error_does_not_retry(self):
        MockBrowser.mode = "permission"
        self.editor.parse_table()
        self.pump(lambda: not self.editor._parse_controller.busy)
        self.assertEqual(MockBrowser.attempts, 1)
        self.assertIn("无权限", self.editor.lbl.cget("text"))
        self.assertEqual(MockBrowser.page_closed, 1)

    def test_other_task_lock_prevents_browser_and_restores(self):
        with FileLock("task"):
            self.editor.parse_table()
            self.pump(lambda: not self.editor._parse_controller.busy)
        self.assertEqual(MockBrowser.attempts, 0)
        self.assertIn("另一个 FineOps", self.editor.lbl.cget("text"))
        self.assertTrue(self.editor.save_button.instate(["!disabled"]))

    def test_invalid_url_never_starts_thread(self):
        self.editor.e_url.delete(0, "end")
        self.editor.e_url.insert(0, "https://invalid.example/base/b?table=t&view=v")
        self.assertFalse(self.editor.parse_table())
        self.assertFalse(self.editor._parse_controller.busy)
        self.assertIsNone(self.editor._parse_controller.thread)
        self.assertEqual(MockBrowser.attempts, 0)

    def test_editor_preserves_legacy_and_new_record_identity(self):
        self.editor.destroy()
        original = {"id": "task", "base_url": URL, "records": [
            {"name": "旧行", "values": {}},
            {"id": "stable-id", "name": "新行", "values": {}}]}
        self.editor = app.TaskEditor(self.root, original)
        self.editor.withdraw()
        self.assertEqual([r["id"] for r in self.editor.records], ["0", "stable-id"])
        self.editor.cur = 1
        self.editor.copy_record()
        copied = self.editor.records[2]["id"]
        self.assertNotEqual(copied, "stable-id")
        self.editor.add_record()
        self.assertEqual(len({r["id"] for r in self.editor.records}), 4)
        self.assertEqual(original["records"][1]["id"], "stable-id")


if __name__ == "__main__":
    unittest.main()
