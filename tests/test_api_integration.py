"""Cross-module contracts using temporary data, real Tk, and mock external APIs."""
import copy
import datetime as dt
import gc
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import test_support  # isolated default application state
import fineops_gui as gui
import weekly_load_report as core


URL = "https://demo.feishu.cn/base/baseDemo?table=tblDemo&view=vewDemo"


def task(identity="t1", name="目标1"):
    return {"id": identity, "name": name, "base_url": URL, "enabled": True,
            "records": [{"name": "记录1", "values": {
                "备注": {"kind": "text", "mode": "manual", "value": "合成测试"}}}]}


class ContractTests(unittest.TestCase):
    def test_empty_task_list_does_not_resurrect_legacy_tasks(self):
        cfg = {"feishu_tasks": [], "feishu_web": {"tables": {"BI": {"base_url": URL}}}}
        self.assertEqual(core.load_tasks(cfg), [])
        self.assertEqual(core._feishu_tasks_readonly(cfg), [])
        with patch.object(core, "save_config") as save:
            self.assertEqual(len(core.load_tasks({"feishu_web": cfg["feishu_web"]})), 1)
            save.assert_not_called()
        self.assertEqual(core.migrate_feishu_tasks(core.DEFAULT_CONFIG), [])

    def test_check_targets_correct_table_and_releases_cdp(self):
        cfg = {"feishu_tasks": [task()]}
        browser = Mock()
        browser._cdp_alive.return_value = True
        browser.page.js.return_value = URL
        browser.page_error.return_value = ""
        browser.goto_table.return_value = True
        with patch.object(core, "FeishuWeb", return_value=browser):
            state, message = core.env_check_feishu(cfg)
        self.assertEqual(state, "ok")
        self.assertIn("demo.feishu.cn", message)
        self.assertEqual(browser.goto_table.call_args.args[0]["table_id"], "tblDemo")
        browser.wait_params.assert_called_once_with(timeout=25, need={"tblDemo"})
        browser.page.close.assert_called_once()

    def test_check_does_not_accept_unrelated_tenant_or_hide_cancellation(self):
        cfg = {"feishu_tasks": [task()]}
        browser = Mock()
        browser._cdp_alive.return_value = True
        browser.page.js.return_value = URL.replace("demo.feishu.cn", "other.feishu.cn")
        browser.page_error.return_value = ""
        browser.goto_table.return_value = False
        with patch.object(core, "FeishuWeb", return_value=browser):
            self.assertEqual(core.env_check_feishu(cfg)[0], "unavailable")
        browser.page.close.assert_called_once()
        browser.reset_mock()
        browser.connect.side_effect = core.Cancelled("cancel")
        with patch.object(core, "FeishuWeb", return_value=browser), self.assertRaises(core.Cancelled):
            core.env_check_feishu(cfg)
        browser.page.close.assert_called_once()

    def test_legacy_record_ids_keep_existing_keys_after_reorder_or_delete(self):
        old_task = task()
        old_task["records"].append({"name": "记录2", "values": {"文本": {"mode": "manual", "value": "test"}}})
        target = core._feishu_target(old_task)
        before = [core._feishu_record_key(old_task, i, target) for i in range(2)]
        core._ensure_record_ids(old_task)
        self.assertEqual([r["id"] for r in old_task["records"]], ["0", "1"])
        self.assertEqual([core._feishu_record_key(old_task, i, target) for i in range(2)], before)
        old_task["records"].reverse()
        self.assertEqual(core._feishu_record_key(old_task, 0, target), before[1])
        old_task["records"].pop(1)
        self.assertEqual(core._feishu_record_key(old_task, 0, target), before[1])
        self.assertNotEqual(core.new_task_id(), core.new_task_id())


@unittest.skipUnless(core._TK_OK, "Tk unavailable")
class GuiContractTests(unittest.TestCase):
    def setUp(self):
        gc.disable()
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.old = self.directory / "old"
        self.old.mkdir()
        self.patches = []
        for p in (
            patch.dict(os.environ, {"FINEOPS_DATA_DIR": str(self.directory / "new")}),
            patch.object(core, "load_config", side_effect=lambda: copy.deepcopy(core.DEFAULT_CONFIG)),
            patch.object(core, "LOG_FILE", str(self.directory / "run.log")),
            patch.object(core, "CONFIG_FILE", str(self.directory / "config.json")),
            patch.object(core, "save_config", return_value=True),
            patch.object(core, "FineOps", side_effect=AssertionError("live FineOps forbidden")),
            patch.object(core, "FeishuWeb", side_effect=AssertionError("live browser forbidden")),
            patch.object(core, "log"),
            patch.object(gui.messagebox, "showinfo"),
            patch.object(gui.messagebox, "showerror"),
            patch.object(gui.messagebox, "askyesno", return_value=True),
        ):
            p.start()
            self.patches.append(p)
        self.app = gui.App(core, demo=True)
        self.app.withdraw()
        self.app.demo = False

    def tearDown(self):
        if self.app.controller.busy:
            self.app.controller.cancel()
            self.pump(lambda: not self.app.controller.busy)
        for token in self.app.tk.splitlist(self.app.tk.call("after", "info")):
            self.app.after_cancel(token)
        self.app.destroy()
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()
        gc.collect()
        gc.enable()

    def pump(self, predicate):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            self.app.update()
            if predicate():
                return
            time.sleep(.005)
        self.fail("worker did not complete")

    def test_tuple_login_check_callback_and_selected_target(self):
        self.app.tasks = [task(), task("t2", "目标2")]
        self.app.refresh_tasks()
        self.app.task_tree.selection_set("t2")
        with patch.object(core, "env_check_feishu", return_value=("ok", "模拟目标会话正常")) as check:
            self.app.check_feishu()
            self.pump(lambda: not self.app.controller.busy)
        self.assertEqual([t["id"] for t in check.call_args.args[0]["feishu_tasks"]], ["t2"])
        self.assertIn("模拟目标会话正常", gui.messagebox.showinfo.call_args.args[1])
        gui.messagebox.showerror.assert_not_called()
        self.assertIn("登录态正常", self.app.status.get())

    def test_logged_out_check_stops_before_other_tenants(self):
        self.app.tasks = [task(), task("t2", "目标2")]
        self.app.refresh_tasks()
        with patch.object(core, "env_check_feishu", return_value=("logged_out", "请扫码")) as check:
            self.app.check_feishu()
            self.pump(lambda: not self.app.controller.busy)
        self.assertEqual(check.call_count, 1)
        self.assertIn("需要处理", self.app.status.get())

    def test_demo_task_editor_cannot_start_external_parser(self):
        self.app.demo = True
        with patch.object(core, "TaskEditor", side_effect=AssertionError("editor launched")):
            for method in (self.app.add_task, self.app.edit_task):
                with self.subTest(method=method.__name__), self.assertRaisesRegex(ValueError, "演示模式"):
                    method()

    def test_failed_task_edits_leave_original_selection_config_and_list(self):
        app = self.app
        app.tasks = app.cfg["feishu_tasks"] = [task()]
        app.refresh_tasks()
        app.task_tree.selection_set("t1")
        original = copy.deepcopy(app.cfg)
        core.save_config.return_value = False
        with patch.object(core, "TaskEditor") as editor, patch.object(app, "wait_window"):
            for action in (app.add_task, app.edit_task, app.remove_task, app.toggle_task):
                with self.subTest(action=action.__name__):
                    editor.return_value.result = task("t2" if action == app.add_task else "t1", "新名称")
                    with self.assertRaisesRegex(RuntimeError, "设置保存失败"):
                        action()
                    self.assertEqual(app.cfg, original)
                    self.assertEqual(app.tasks, [task()])
                    self.assertEqual(app.task_tree.selection(), ("t1",))
                    self.assertNotEqual(core.save_config.call_args.args[0]["feishu_tasks"], app.tasks)
        core.save_config.return_value = True
        app.toggle_task()
        self.assertFalse(app.tasks[0]["enabled"])
        self.assertEqual(app.tasks, app.cfg["feishu_tasks"])
        self.assertEqual(app.task_tree.item("t1", "values")[-1], "否")
        self.assertEqual(app.task_tree.selection(), ("t1",))

    def test_import_clears_previous_results_and_actions(self):
        app = self.app
        app.preview = {"rows": [{"target": "BI", "metric": "CPU"}]}
        app.preview_key = "old"
        app.preview_status.set("old")
        app.result_file = self.write_old({**core.DEFAULT_CONFIG, "cpu_window": "1m", "feishu_tasks": []})
        app.render_results()
        app.quick_panel.rows = [{"status": "有效"}]
        self.assertEqual(app.stat_vars[0].get(), "1")
        with patch.object(gui.filedialog, "askopenfilename", return_value=app.result_file):
            app.import_config()
        self.assertFalse(app.quick_panel.rows)
        self.assertEqual(app.quick_panel.cpu.get(), "1m")
        self.assertTrue(all(var.get() == "—" for var in app.stat_vars))
        self.assertIn("重新采集", app.preview_status.get())
        self.assertFalse(app.result_file)
        self.assertTrue(app.generate_button.instate(["disabled"]))
        self.assertTrue(app.reveal_button.instate(["disabled"]))

    def test_rejected_import_preserves_current_settings_and_history(self):
        path = self.write_old({**core.DEFAULT_CONFIG, "feishu_tasks": [task()]})
        (self.old / "pressure_store.json").write_text('{}', encoding="utf-8")
        original = copy.deepcopy(self.app.cfg)
        inputs = {key: var.get() for key, var in self.app.vars.items()}
        core.save_config.return_value = False
        with patch.object(gui.filedialog, "askopenfilename", return_value=path), self.assertRaises(RuntimeError):
            self.app.import_config()
        self.assertEqual(self.app.cfg, original)
        self.assertEqual(self.app.tasks, [])
        self.assertEqual(inputs, {key: var.get() for key, var in self.app.vars.items()})
        self.assertFalse((Path(os.environ["FINEOPS_DATA_DIR"]) / "pressure_store.json").exists())

    def test_auto_output_path_is_part_of_first_preview(self):
        self.app.demo = True
        self.app.vars["out"].set("")
        with patch.object(core, "suggest_output", return_value=str(self.directory / "auto.xlsx")):
            first = self.app.report_args()
        self.assertEqual(first[0]["last_out"], first[2])
        self.assertEqual(first[-1], self.app.report_args()[-1])

    def write_old(self, cfg):
        path = self.old / "config.json"
        path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def test_import_legacy_rows_only_saves_once_after_confirmation(self):
        original = copy.deepcopy(self.app.cfg)
        path = self.write_old({**core.DEFAULT_CONFIG, "feishu_tasks": [task()]})
        with patch.object(gui.filedialog, "askopenfilename", return_value=path):
            gui.messagebox.askyesno.return_value = False
            self.app.import_config()
            core.save_config.assert_not_called()
            self.assertEqual(self.app.cfg, original)
            gui.messagebox.askyesno.return_value = True
            self.app.import_config()
        core.save_config.assert_called_once()
        self.assertEqual(core.save_config.call_args.args[0]["feishu_tasks"][0]["records"][0]["id"], "0")
        self.assertNotIn("id", json.loads(Path(path).read_text(encoding="utf8"))["feishu_tasks"][0]["records"][0])

    def test_invalid_import_with_unmigrated_records_never_saves(self):
        path = self.write_old({**core.DEFAULT_CONFIG, "feishu_tasks": [task(), task()]})
        with patch.object(gui.filedialog, "askopenfilename", return_value=path), self.assertRaises(ValueError):
            self.app.import_config()
        core.save_config.assert_not_called()

    def test_import_does_not_inherit_password_choice_profile_or_autostart(self):
        cfg = {**copy.deepcopy(core.DEFAULT_CONFIG), "password": "synthetic-password",
               "remember_password": True, "autostart_enabled": True,
               "feishu_web": {"profile": "C:/old-machine/private-profile"}, "feishu_tasks": []}
        self.app.remember.set(True)
        path = self.write_old(cfg)
        with patch.object(gui.filedialog, "askopenfilename", return_value=path):
            self.app.import_config()
        saved = core.save_config.call_args.args[0]
        self.assertFalse(self.app.remember.get())
        self.assertFalse(saved["remember_password"])
        self.assertFalse(saved["autostart_enabled"])
        self.assertNotIn("profile", saved["feishu_web"])
        self.assertEqual(self.app.tasks, [])
        self.assertTrue(Path(path).exists())

    def test_corrupt_historical_json_blocks_import_before_mutation(self):
        path = self.write_old({**copy.deepcopy(core.DEFAULT_CONFIG), "feishu_tasks": []})
        (self.old / "pressure_store.json").write_text('{broken', encoding="utf-8")
        original = copy.deepcopy(self.app.cfg)
        with patch.object(gui.filedialog, "askopenfilename", return_value=path), self.assertRaises(ValueError):
            self.app.import_config()
        self.assertEqual(self.app.cfg, original)
        core.save_config.assert_not_called()
        self.assertFalse((Path(os.environ["FINEOPS_DATA_DIR"]) / "pressure_store.json").exists())

    def test_import_preserves_existing_ledger_and_shows_exact_targets(self):
        cfg = {**copy.deepcopy(core.DEFAULT_CONFIG), "feishu_tasks": [task()]}
        path = self.write_old(cfg)
        new = Path(os.environ["FINEOPS_DATA_DIR"]) / "feishu_ledger.json"
        original = {"existing": {"ids": {"t1": ["recExisting"]}}}
        new.write_text(json.dumps(original), encoding="utf-8")
        (self.old / "feishu_ledger.json").write_text(json.dumps({"old": {}}), encoding="utf-8")
        with patch.object(gui.filedialog, "askopenfilename", return_value=path):
            self.app.import_config()
        self.assertEqual(json.loads(new.read_text(encoding="utf-8")), original)
        self.assertIn(URL, gui.messagebox.askyesno.call_args.args[1])
        self.assertEqual(self.app.tasks[0]["id"], "t1")


if __name__ == "__main__":
    unittest.main()
