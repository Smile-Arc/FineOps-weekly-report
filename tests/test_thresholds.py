import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_support
import weekly_load_report as app
import fineops_thresholds as editor
from test_excel import make_template


class ThresholdTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        self.src = self.path / "template.xlsx"
        make_template(self.src)
        self.original = self.src.read_bytes()
        self.snapshot = app.validate_template(str(self.src))["thresholds"]
        self.saved_path = self.path / "thresholds.json"
        self.patch = patch.object(app, "THRESH_FILE", str(self.saved_path))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_reads_template_in_worker_and_preserves_exact_text_semantics(self):
        loaded = editor.load_editor_data(app, str(self.src))
        self.assertEqual(loaded["thresholds"], self.snapshot)
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["header"]["7"] = "CPU 平均 ＞70％ 且 峰值 ＞80％"
        snapshot["notes"][app.APP_METRICS[-1][0]] = [">7s预警\n>10s扩容", ">7s预警\n>10s扩容"]
        validated = editor.validate_snapshot(app, snapshot)
        self.assertEqual(validated, snapshot)
        self.assertEqual(app.parse_header_rule(validated["header"]["7"]), ([.7, .8], "and"))
        self.assertEqual(app.parse_note(validated["notes"][app.APP_METRICS[-1][0]][0]), (7, 10))
        self.assertEqual(self.src.read_bytes(), self.original)

    def test_saved_snapshot_is_preferred_only_when_selected_and_template_rows_merge(self):
        saved = copy.deepcopy(self.snapshot)
        saved["header"]["7"] = "CPU 平均 >60% & 峰值 >75%"
        omitted = next(iter(saved["notes"]))
        del saved["notes"][omitted]
        self.saved_path.write_text(json.dumps(saved), encoding="utf-8")
        self.assertEqual(editor.load_editor_data(app, str(self.src))["thresholds"], self.snapshot)
        selected = editor.load_editor_data(app, str(self.src), True)["thresholds"]
        self.assertEqual(selected["header"]["7"], saved["header"]["7"])
        self.assertEqual(selected["notes"][omitted], self.snapshot["notes"][omitted])
        self.assertEqual(editor.load_editor_data(app, "")["thresholds"], saved)

    def test_missing_rules_ambiguous_extra_thresholds_and_lost_warning_are_rejected(self):
        cases = []
        no_header = copy.deepcopy(self.snapshot); del no_header["header"]["7"]; cases.append(no_header)
        no_unit = copy.deepcopy(self.snapshot); no_unit["header"]["7"] = "CPU >70"; cases.append(no_unit)
        no_label = copy.deepcopy(self.snapshot); no_label["header"]["7"] = ">70%"; cases.append(no_label)
        too_many = copy.deepcopy(self.snapshot); too_many["header"]["7"] = "CPU >60% >70% >80%"; cases.append(too_many)
        no_warning = copy.deepcopy(self.snapshot); no_warning["notes"][app.APP_METRICS[0][0]][0] = "未设置"; cases.append(no_warning)
        for snapshot in cases:
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                editor.save_snapshot(app, snapshot)
        self.assertFalse(self.saved_path.exists())
        self.assertEqual(self.src.read_bytes(), self.original)

    def test_save_only_changes_local_snapshot_and_atomic_failure_keeps_previous(self):
        editor.save_snapshot(app, self.snapshot)
        previous = self.saved_path.read_bytes()
        self.assertEqual(json.loads(previous), self.snapshot)
        with patch.object(editor, "atomic_json", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                editor.save_snapshot(app, self.snapshot)
        self.assertEqual(self.saved_path.read_bytes(), previous)
        self.assertEqual(self.src.read_bytes(), self.original)

    def test_open_editor_queues_read_and_does_not_create_widgets_in_worker(self):
        fake = Mock()
        fake.core = app
        fake.vars = {"src": Mock(get=Mock(return_value=str(self.src)))}
        fake.saved_thresholds.get.return_value = False
        fake.start.return_value = True
        with patch.object(editor, "_show_editor") as show:
            self.assertTrue(editor.open_editor(fake))
            name, worker, done = fake.start.call_args.args
            self.assertEqual(name, "读取阈值设置")
            show.assert_not_called()
            data = worker()
            show.assert_not_called()
            done(data)
            show.assert_called_once_with(fake, data)


if __name__ == "__main__":
    unittest.main()
