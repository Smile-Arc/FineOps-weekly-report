"""Offline Feishu tests: no browser, network, credentials or real tables."""
import copy
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_support  # isolated default application state
import weekly_load_report as app


DAY = dt.date(2026, 12, 12)
URL = "https://demo.feishu.cn/base/baseDemo?table=tblDemo&view=vewDemo"


def config():
    return {"feishu_tasks": [{"id": "task1", "name": "巡检", "enabled": True,
            "base_url": URL,
            "schema": {"fields": {"数值": {"id": "fldNumber", "type": 2}}},
            "records": [{"name": "记录1", "values": {
                "数值": {"kind": "number", "mode": "manual", "value": 0.5}}}]}]}


class OfflineBrowser(app.FeishuWeb):
    sends = []
    failure = None
    instances = 0

    def __init__(self, cfg):
        super().__init__(cfg)
        type(self).instances += 1
        self.revs = {"tblDemo": 1}
        self.page = type("Page", (), {"close": lambda _: None})()

    def ensure_browser(self, url, minimized=True):
        return "mock"

    def connect(self, url, wait_login=None):
        return self.page

    def page_error(self):
        return ""

    def wait_params(self, **kwargs):
        return True

    def goto_table(self, task, **kwargs):
        self.revs[task["table_id"]] = 1
        return True

    def send_ops(self, table_id, ops, **kwargs):
        journal = app.load_feishu_ledger()[DAY.isoformat()]["operations"]
        # The durable pending record must exist before the external mutation.
        assert any(row["state"] in ("pending", "deleting") for row in journal.values())
        type(self).sends.append((table_id, copy.deepcopy(ops)))
        if type(self).failure:
            raise type(self).failure
        return True


class FeishuTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "feishu_ledger.json")
        for p in (patch.dict(os.environ, {"FINEOPS_DATA_DIR": self.temp.name}),
                  patch.object(app, "FEISHU_WEB_LEDGER", self.path),
                  patch.object(app, "load_pressure_store", return_value={}),
                  patch.object(app, "load_usercnt_store", return_value={}),
                  patch.object(app, "log"),
                  patch.object(app, "interruptible_wait")):
            p.start()
            self.addCleanup(p.stop)
        OfflineBrowser.sends = []
        OfflineBrowser.failure = None
        OfflineBrowser.instances = 0

    def test_dry_run_is_local_even_when_metric_missing(self):
        cfg = config()
        cfg["feishu_tasks"][0]["records"][0]["values"]["数值"] = {
            "kind": "number", "mode": "source", "value": "BI · 调度压力峰值"}
        original = copy.deepcopy(cfg)
        with patch.object(app, "FeishuWeb", side_effect=AssertionError("browser")), \
                patch.object(app, "FineOps", side_effect=AssertionError("network")), \
                patch.object(app, "save_config", side_effect=AssertionError("config write")), \
                patch.object(app, "save_pressure_store", side_effect=AssertionError("data write")):
            preview = app.preview_inspection_web(cfg, DAY)
            self.assertTrue(preview["rows"][0]["missing"])
            self.assertEqual(app.push_inspection_web(cfg, DAY, dry=True), 0)
        self.assertEqual(cfg, original)
        self.assertFalse(Path(self.path).exists())

    def test_formal_write_requires_matching_preview(self):
        with self.assertRaisesRegex(RuntimeError, "预览"):
            app.push_inspection_web(config(), DAY)
        cfg = config()
        preview = app.preview_inspection_web(cfg, DAY)
        cfg["feishu_tasks"][0]["records"][0]["values"]["数值"]["value"] = 12
        with self.assertRaisesRegex(RuntimeError, "内容已变化"):
            app.push_inspection_web(cfg, DAY, expected_preview=preview)

    def test_success_is_journalled_per_row_and_not_repeated(self):
        cfg = config()
        preview = app.preview_inspection_web(cfg, DAY)
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            self.assertEqual(app.push_inspection_web(cfg, DAY, expected_preview=preview), 1)
            self.assertEqual(app.push_inspection_web(cfg, DAY, expected_preview=preview), 0)
        self.assertEqual(len(OfflineBrowser.sends), 1)
        # 0.5 remains 0.5, not truncated to zero.
        self.assertEqual(OfflineBrowser.sends[0][1][1]["actions"][0]["data"]["fldNumber"]["value"], 0.5)
        state = app.load_feishu_ledger()[DAY.isoformat()]["operations"]
        self.assertEqual(next(iter(state.values()))["state"], "confirmed")

    def test_unknown_result_is_not_replayed_or_automatically_deleted(self):
        cfg = config()
        preview = app.preview_inspection_web(cfg, DAY)
        OfflineBrowser.failure = TimeoutError("receipt timeout")
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            with self.assertRaises(TimeoutError):
                app.push_inspection_web(cfg, DAY, expected_preview=preview)
            self.assertEqual(len(OfflineBrowser.sends), 1)
            with self.assertRaisesRegex(RuntimeError, "待核对"):
                app.push_inspection_web(cfg, DAY, expected_preview=preview)
        self.assertEqual(app.preview_inspection_web(cfg, DAY)["rows"][0]["status"], "待核对")
        with self.assertRaisesRegex(RuntimeError, "禁止清除"):
            app.clear_ledger_day(DAY)

    def two_rows(self):
        cfg = config()
        records = cfg["feishu_tasks"][0]["records"]
        records.append(dict(copy.deepcopy(records[0]), name="记录2"))
        return cfg

    def test_legacy_names_still_block_duplicates_after_another_row_is_added(self):
        cfg = self.two_rows()
        names = {"task1": ["记录1"]}
        for day in (names, {"content": names, "ids": {"task1": ["old1"]}}):
            with self.subTest(day=day), patch.object(app, "FeishuWeb", OfflineBrowser):
                app.save_feishu_ledger({DAY.isoformat(): day})
                before = app.preview_inspection_web(cfg, DAY)
                self.assertEqual(app.push_inspection_web(cfg, DAY, expected_preview=before), 1)
                after = app.preview_inspection_web(cfg, DAY)
                self.assertEqual([r["status"] for r in after["rows"]], ["今日已登记"] * 2)
                self.assertEqual(app.push_inspection_web(cfg, DAY, expected_preview=after), 0)
        self.assertEqual(len(OfflineBrowser.sends), 2)

    def test_preview_before_commit_or_undo_cannot_replay_after_undo(self):
        cfg = self.two_rows()
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            pending = app.preview_inspection_web(cfg, DAY)
            app.push_inspection_web(cfg, DAY, expected_preview=pending)
            confirmed = app.preview_inspection_web(cfg, DAY)
            app.undo_inspection_web(cfg, DAY, expected_preview=app.preview_undo_inspection_web(DAY))
            for stale in (pending, confirmed):
                with self.subTest(stale=stale), self.assertRaisesRegex(RuntimeError, "重新预览"):
                    app.push_inspection_web(cfg, DAY, expected_preview=stale)
            self.assertEqual(len(OfflineBrowser.sends), 4)
            fresh = app.preview_inspection_web(cfg, DAY)
            self.assertEqual(app.push_inspection_web(cfg, DAY, expected_preview=fresh), 2)

    def test_undo_preflights_every_selected_operation_before_connecting(self):
        cfg = self.two_rows()
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            app.push_inspection_web(cfg, DAY, expected_preview=app.preview_inspection_web(cfg, DAY))
            ledger = app.load_feishu_ledger()
            for change in ({"state": "unknown"}, {"record_id": ""}, {"target": {}}, {"target": {"url": URL}}):
                changed = copy.deepcopy(ledger)
                list(changed[DAY.isoformat()]["operations"].values())[1].update(change)
                app.save_feishu_ledger(changed)
                with self.subTest(change=change), self.assertRaisesRegex(RuntimeError, "核对"):
                    app.undo_inspection_web(cfg, DAY, expected_preview=app.preview_undo_inspection_web(DAY))
                self.assertEqual(app.load_feishu_ledger(), changed)
                self.assertEqual(OfflineBrowser.instances, 1)
                self.assertEqual(len(OfflineBrowser.sends), 2)

    def test_incomplete_undo_receipt_keeps_uncertain_row_blocked(self):
        cfg = self.two_rows()
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            app.push_inspection_web(cfg, DAY, expected_preview=app.preview_inspection_web(cfg, DAY))
            preview = app.preview_undo_inspection_web(DAY)
            with patch.object(OfflineBrowser, "del_records", side_effect=[1, 0]), self.assertRaisesRegex(RuntimeError, "待核对"):
                app.undo_inspection_web(cfg, DAY, expected_preview=preview)
        rows = app.preview_inspection_web(cfg, DAY)["rows"]
        self.assertEqual([r["status"] for r in rows], ["待填报", "待核对"])

    def test_new_row_with_same_name_uses_own_identity(self):
        cfg = config()
        app._ensure_record_ids(cfg["feishu_tasks"][0])
        preview = app.preview_inspection_web(cfg, DAY)
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            app.push_inspection_web(cfg, DAY, expected_preview=preview)
        extra = copy.deepcopy(cfg["feishu_tasks"][0]["records"][0])
        extra["id"] = "new-record"
        cfg["feishu_tasks"][0]["records"].append(extra)
        preview = app.preview_inspection_web(cfg, DAY)
        self.assertEqual([row["status"] for row in preview["rows"]], ["今日已登记", "待填报"])

    def test_cancellation_propagates_and_preserves_unknown_state(self):
        cfg = config()
        preview = app.preview_inspection_web(cfg, DAY)
        OfflineBrowser.failure = app.Cancelled("cancel")
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            with self.assertRaises(app.Cancelled):
                app.push_inspection_web(cfg, DAY, expected_preview=preview)
        row = next(iter(app.load_feishu_ledger()[DAY.isoformat()]["operations"].values()))
        self.assertEqual(row["state"], "unknown")

    def test_failed_pending_save_prevents_external_write(self):
        cfg = config()
        preview = app.preview_inspection_web(cfg, DAY)
        with patch.object(app, "FeishuWeb", OfflineBrowser), \
                patch.object(app, "save_feishu_ledger", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                app.push_inspection_web(cfg, DAY, expected_preview=preview)
        self.assertEqual(OfflineBrowser.sends, [])

    def test_corrupt_ledger_fails_closed(self):
        Path(self.path).write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "避免重复"):
            app.preview_inspection_web(config(), DAY)

    def test_undo_uses_saved_target_after_task_changes(self):
        cfg = config()
        preview = app.preview_inspection_web(cfg, DAY)
        with patch.object(app, "FeishuWeb", OfflineBrowser):
            app.push_inspection_web(cfg, DAY, expected_preview=preview)
            cfg["feishu_tasks"][0]["base_url"] = URL.replace("tblDemo", "tblOther")
            undo = app.preview_undo_inspection_web(DAY)
            self.assertEqual(app.undo_inspection_web(cfg, DAY, expected_preview=undo), 1)
        self.assertEqual(OfflineBrowser.sends[-1][0], "tblDemo")
        op = OfflineBrowser.sends[-1][1]
        self.assertEqual(op["command"], "DeleteRecordsV2")
        self.assertEqual(app.preview_inspection_web(config(), DAY)["rows"][0]["status"], "待填报")

    def test_schema_does_not_guess_other_tables_or_orphan_options(self):
        schema = app.FeishuWeb._schema_from_items([
            {"id": "fldOther", "name": "数值", "type": 2, "tid": "tblOther"}], table_id="tblDemo")
        self.assertEqual(schema["fields"], {})

    def test_invalid_or_credential_bearing_target_rejected(self):
        for url in ("http://demo.feishu.cn/base/baseDemo?table=tblDemo&view=vewDemo",
                    "https://demo.feishu.cn.evil.test/base/baseDemo?table=tblDemo&view=vewDemo",
                    "https://user:secret@demo.feishu.cn/base/baseDemo?table=tblDemo&view=vewDemo"):
            cfg = config()
            cfg["feishu_tasks"][0]["base_url"] = url
            with self.subTest(url=url), self.assertRaises(ValueError):
                app.preview_inspection_web(cfg, DAY)

    def test_missing_or_nonfinite_field_does_not_create_empty_record(self):
        browser = OfflineBrowser({})
        task = dict(config()["feishu_tasks"][0], table_id="tblDemo", view_id="vewDemo")
        for fields in ({}, {"数值": {"value": "NaN", "kind": "number"}},
                       {"不存在": {"value": "hello", "kind": "text"}}):
            with self.subTest(fields=fields), self.assertRaises(RuntimeError):
                browser.write_task_records(task, DAY, [{"name": "记录", "cells": fields}])
        self.assertEqual(OfflineBrowser.sends, [])


class AckPage:
    """Decode the synthetic frame to echo its actual signature, never a guessed ID."""
    def __init__(self, accepted):
        self.accepted = accepted
        self.signature = ""

    def js(self, expression, **kwargs):
        if "Number(window.__wsN" in expression:
            return 4
        if "s.send(new Uint8Array" in expression:
            import re
            frame = bytes(int(x) for x in re.search(r"Uint8Array\(\[([\d,]+)\]", expression).group(1).split(","))
            body = next(value for number, _wt, value in app._pb_parse(frame) if number == 8)
            self.signature = json.loads(body)["data"]["signature"]
            return "sent|mock"
        if "__wsRecv" in expression:
            messages = [json.dumps({"type": "APPLY_FINISH", "token": "tblDemo", "version": 2})]
            if self.accepted:
                messages.append(json.dumps({"type": "ACCEPT_COMMIT", "signature": self.signature}))
            return json.dumps(messages)
        return True


class AckTests(unittest.TestCase):
    def test_table_version_alone_is_not_a_success_receipt(self):
        browser = app.FeishuWeb({})
        browser.revs = {"tblDemo": 1}
        browser.page = AckPage(False)
        with patch.object(browser, "_wait_socket", return_value=True), \
                patch.object(app, "interruptible_wait"), self.assertRaisesRegex(RuntimeError, "待核对"):
            browser.send_ops("tblDemo", {"command": "mock"}, timeout=0.01)

    def test_own_accept_and_same_table_new_version_required(self):
        browser = app.FeishuWeb({})
        browser.revs = {"tblDemo": 1}
        browser.page = AckPage(True)
        with patch.object(browser, "_wait_socket", return_value=True), patch.object(app, "interruptible_wait"):
            self.assertTrue(browser.send_ops("tblDemo", {"command": "mock"}, timeout=0.1))
        self.assertEqual(browser.revs["tblDemo"], 2)


if __name__ == "__main__":
    unittest.main()
